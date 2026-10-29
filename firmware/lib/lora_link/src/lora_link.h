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

// Driver SX1262 da RadioHead com dois ajustes para o Heltec V3:
//  - espera o pino BUSY por ate 100 ms (a RadioHead desiste em 10 ms e manda o comando assim
//    mesmo; o radio ignora comando recebido ocupado e aparece "waitUntilNotBusy TIMEOUT");
//  - liga o TCXO com a tensao certa e recalibra o radio com ele ligado. O init() da RadioHead
//    calibra antes de ligar o TCXO e usa 3,3 V com 100 us de partida, o que deixa a frequencia
//    fora e os pacotes chegam com erro de CRC.
class Sx1262Heltec : public RH_SX126x {
 public:
  Sx1262Heltec(uint8_t nss, uint8_t dio1, uint8_t busy, uint8_t reset)
      : RH_SX126x(nss, dio1, busy, reset), busyPin_(busy) {}

  // Chamar depois do init(). volts: tensao do TCXO; startupUs: tempo de partida.
  bool configureTcxo(float volts, uint32_t startupUs) {
    setModeIdle();
    bool ok = setTCXO(volts, startupUs);
    ok = calibrate(RH_SX126x_CALIBRATE_ALL) && ok;
    return ok;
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
  uint32_t retransmissions() { return manager_.retransmissions(); }

 private:
  bool buildFrame(lp::MsgType type, const uint8_t* body, uint8_t len);

  Config cfg_;
  Sx1262Heltec driver_;
  RHReliableDatagram manager_;
  uint8_t tx_[RH_SX126x_MAX_MESSAGE_LEN];
  uint8_t txLen_ = 0;
};
