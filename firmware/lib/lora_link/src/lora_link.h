// Enlace LoRa sobre a biblioteca RadioHead.
//
// A RadioHead cuida de tudo que antes era feito a mao em lora_protocol:
//   - enderecamento de origem e destino (cabecalho de 4 bytes: to, from, id, flags)
//   - confirmacao (ACK), retransmissao e timeout (RHReliableDatagram)
//   - descarte de mensagens repetidas
//   - CRC do pacote (feito pelo proprio radio)
//
// O que continua nosso e so o conteudo da mensagem: o primeiro byte do payload diz o tipo
// (lp::MsgType) e o resto segue o formato de docs/protocolo-lora.md, secao "Tipos".
#pragma once

#include <Arduino.h>
#include <RHReliableDatagram.h>
#include <RH_SX126x.h>

#include "lora_protocol.h"  // so o enum MsgType e os helpers de payload

// Driver SX1262 da RadioHead com ajustes para o Heltec V3 (ESP32-S3):
//  - Espera do pino BUSY. A RadioHead espera com delay(1) dentro de uma secao critica
//    (interrupcoes desligadas); no ESP32 esse delay nao espera de verdade, entao ela desiste
//    na hora, imprime "waitUntilNotBusy TIMEOUT" e manda o comando com o radio ocupado, que o
//    ignora. Aqui a espera usa delayMicroseconds (espera ativa) e vai ate 100 ms.
//  - DIO1 lido no loop, sem interrupcao. A RadioHead trata o DIO1 numa rotina de interrupcao
//    que usa o SPI; no ESP32 isso nao funcionou (o TX_DONE nunca era tratado e o envio travava).
//    Aqui o pino e conferido em available() e durante a espera do envio, fora da interrupcao.
//  - TCXO. O init() da RadioHead calibra antes de ligar o TCXO e o liga em 3,3 V com 100 us de
//    partida. configureTcxo() poe a tensao da placa, 5 ms de partida, e recalibra com ele ligado.
class Sx1262Heltec : public RH_SX126x {
 public:
  // O DIO1 nao e passado para a RadioHead (RH_INVALID_PIN): assim ela nao instala a interrupcao.
  Sx1262Heltec(uint8_t nss, uint8_t dio1, uint8_t busy, uint8_t reset)
      : RH_SX126x(nss, RH_INVALID_PIN, busy, reset), dio1Pin_(dio1), busyPin_(busy) {}

  bool init() override {
    pinMode(dio1Pin_, INPUT);
    return RH_SX126x::init();
  }

  // Chamar depois do init(). volts: tensao do TCXO; startupUs: tempo de partida.
  // Retorna false se o radio acusar que o TCXO nao partiu (erro XOSC_START, bit 5).
  bool configureTcxo(float volts, uint32_t startupUs) {
    setModeIdle();
    clearDeviceErrors();  // o init() da RadioHead pode ter deixado o erro marcado
    bool ok = setTCXO(volts, startupUs);
    ok = calibrate(RH_SX126x_CALIBRATE_ALL) && ok;
    delay(10);
    return ok && !(deviceErrors() & kErrXoscStart);
  }

  static constexpr uint16_t kErrXoscStart = 0x0020;

  bool available() override {
    service();
    return RH_SX126x::available();
  }

  using RH_SX126x::waitPacketSent;
  bool waitPacketSent() override {
    const uint32_t start = millis();
    while (_mode == RHModeTx) {
      service();
      if (millis() - start > 2000) {
        Serial.printf("ERRO: envio sem TX_DONE (DIO1=%d irq=0x%04x erros=0x%04x)\n",
                      digitalRead(dio1Pin_), getIrqStatus(), deviceErrors());
        setModeIdle();
        return false;
      }
      yield();
    }
    return true;
  }

  // Bits de erro do radio (GetDeviceErrors). bit5 = TCXO/XOSC nao partiu, bit6 = PLL nao travou.
  uint16_t deviceErrors() {
    uint8_t e[2];
    getCommand(RH_SX126x_CMD_GET_DEVICE_ERRORS, e, sizeof(e));
    return (static_cast<uint16_t>(e[0]) << 8) | e[1];
  }

 protected:
  bool waitUntilNotBusy() override {
    const uint32_t start = millis();
    while (digitalRead(busyPin_)) {
      if (millis() - start > 100) {
        Serial.println("ERRO: SX1262 ocupado por mais de 100 ms");
        return false;
      }
      delayMicroseconds(100);
    }
    return true;
  }

 private:
  // Trata o evento do radio (TX_DONE, RX_DONE, erro de CRC) se o DIO1 estiver alto.
  void service() {
    if (digitalRead(dio1Pin_)) handleInterrupt();
  }

  uint8_t dio1Pin_;
  uint8_t busyPin_;
};

class LoraLink {
 public:
  struct Config {
    // Construtor explicito: o compilador do ESP32 (C++11) nao aceita {a, b, c, d}
    // em struct com valores padrao nos membros.
    Config(uint8_t nss, uint8_t dio1, uint8_t busy, uint8_t reset)
        : pinNss(nss), pinDio1(dio1), pinBusy(busy), pinReset(reset) {}

    uint8_t pinNss;
    uint8_t pinDio1;
    uint8_t pinBusy;
    uint8_t pinReset;
    float freqMhz = 915.0;
    int8_t txPowerDbm = 14;
    float tcxoVolts = 1.8;      // Heltec V3 tem TCXO; 0 = sem TCXO
    uint8_t retries = 3;        // RF10
    uint16_t ackTimeoutMs = 400;
  };

  struct Message {
    lp::MsgType type;
    uint8_t from;
    uint8_t to;
    uint8_t id;   // numero de sequencia da RadioHead
    uint8_t len;  // tamanho do corpo, sem o byte de tipo
    uint8_t body[RH_SX126x_MAX_MESSAGE_LEN - 1];
    int16_t rssi;
  };

  LoraLink(const Config& cfg, uint8_t myAddress);

  // Inicia o radio. Retorna false se o radio nao responder.
  bool begin();

  // Envia e espera o ACK (comandos, eventos). Retorna true se o destino confirmou.
  bool sendReliable(uint8_t to, lp::MsgType type, const uint8_t* body, uint8_t len);

  // Envia sem retransmitir (telemetria periodica: se perder uma, a proxima chega em seguida).
  // Retorna true se o destino confirmou.
  bool send(uint8_t to, lp::MsgType type, const uint8_t* body, uint8_t len);

  // Verifica se chegou mensagem. Se chegou, preenche `msg` (e ja respondeu o ACK, se pedido).
  bool poll(Message& msg);

  void setAddress(uint8_t addr) { manager_.setThisAddress(addr); }
  uint8_t address() { return manager_.thisAddress(); }
  int16_t lastRssi() { return driver_.lastRssi(); }
  uint16_t deviceErrors() { return driver_.deviceErrors(); }
  float tcxoVolts() const { return tcxoInUse_; }  // tensao em uso (0 = nenhuma partiu)
  uint32_t retransmissions() { return manager_.retransmissions(); }

 private:
  bool buildFrame(lp::MsgType type, const uint8_t* body, uint8_t len);

  Config cfg_;
  Sx1262Heltec driver_;
  RHReliableDatagram manager_;
  uint8_t tx_[RH_SX126x_MAX_MESSAGE_LEN];
  uint8_t txLen_ = 0;
  float tcxoInUse_ = 0;
};
