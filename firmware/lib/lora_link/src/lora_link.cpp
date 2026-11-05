#include "lora_link.h"

#include <string.h>

LoraLink::LoraLink(const Config& cfg, uint8_t myAddress)
    : cfg_(cfg),
      driver_(cfg.pinNss, cfg.pinDio1, cfg.pinBusy, cfg.pinReset),
      manager_(driver_, myAddress) {}

bool LoraLink::begin() {
  if (!manager_.init()) return false;

  // O init() da RadioHead liga o TCXO em 3,3 V e calibra antes disso. Aqui o TCXO vai para a
  // tensao da placa (10 ms de partida) e o radio e recalibrado com ele ligado. Se o radio
  // acusar que o TCXO nao partiu, tenta as outras tensoes que o SX1262 oferece.
  if (cfg_.tcxoVolts > 0) {
    const float tentativas[] = {cfg_.tcxoVolts, 1.8f, 1.6f, 1.7f, 2.2f, 2.4f, 2.7f, 3.0f, 3.3f};
    for (float v : tentativas) {
      if (driver_.configureTcxo(v, 10000)) {
        tcxoInUse_ = v;
        break;
      }
    }
    if (tcxoInUse_ > 0) {
      Serial.printf("lora_link: TCXO ok em %.1f V\n", tcxoInUse_);
    } else {
      Serial.printf("lora_link: TCXO nao partiu em nenhuma tensao (erros 0x%04x)\n",
                    driver_.deviceErrors());
    }
  }

  driver_.setFrequency(cfg_.freqMhz);  // tambem refaz a calibracao de imagem da faixa
  driver_.setTxPower(cfg_.txPowerDbm);
  // Modulacao: padrao da RadioHead = 125 kHz, CR 4/5, SF7 (igual a versao RadioLib)
  manager_.setRetries(cfg_.retries);
  manager_.setTimeout(cfg_.ackTimeoutMs);
  return true;
}

bool LoraLink::buildFrame(lp::MsgType type, const uint8_t* body, uint8_t len) {
  if (static_cast<size_t>(len) + 1 > sizeof(tx_)) return false;
  tx_[0] = static_cast<uint8_t>(type);
  if (len) memcpy(&tx_[1], body, len);
  txLen_ = len + 1;
  return true;
}

bool LoraLink::sendReliable(uint8_t to, lp::MsgType type, const uint8_t* body, uint8_t len) {
  if (!buildFrame(type, body, len)) return false;
  return manager_.sendtoWait(tx_, txLen_, to);
}

bool LoraLink::send(uint8_t to, lp::MsgType type, const uint8_t* body, uint8_t len) {
  // Tambem passa pelo sendtoWait, mas sem retransmissao. Motivos:
  //  - o RHReliableDatagram do outro lado confirma toda mensagem enderecada a ele de qualquer jeito;
  //  - o filtro de duplicados da RadioHead compara o id da mensagem; usando sempre o sendtoWait,
  //    todo envio ganha um id novo e nenhuma telemetria e descartada por engano.
  if (!buildFrame(type, body, len)) return false;
  manager_.setRetries(0);
  const bool ok = manager_.sendtoWait(tx_, txLen_, to);
  manager_.setRetries(cfg_.retries);
  return ok;
}

bool LoraLink::poll(Message& msg) {
  if (!manager_.available()) return false;
  uint8_t buf[RH_SX126x_MAX_MESSAGE_LEN];
  uint8_t len = sizeof(buf);
  uint8_t from, to, id;
  if (!manager_.recvfromAck(buf, &len, &from, &to, &id)) return false;
  if (len < 1) return false;
  msg.type = static_cast<lp::MsgType>(buf[0]);
  msg.from = from;
  msg.to = to;
  msg.id = id;
  msg.len = len - 1;
  memcpy(msg.body, &buf[1], msg.len);
  msg.rssi = driver_.lastRssi();
  return true;
}
