// ============================================================================
//  MODEM LoRa DO GATEWAY
//
//  O Heltec do gateway é só o "rádio" do Raspberry Pi. Ele não sabe o que é DI, DO, AI,
//  nem quais nós existem: quem entende os pacotes é o serviço lora-ponte, no Pi
//  (gateway/lora-ponte). Assim, um nó com sensores novos não exige regravar o gateway.
//
//  LoRa -> Pi:  todo quadro que chega com CRC do rádio ok, net_id da nossa rede e CRC do
//               protocolo ok vira uma linha  $RX,<n>,<rssi>,<snr>,<hex>*CRC
//  Pi -> LoRa:  $TX,<ref>,<hex>*CRC entra numa fila e é transmitido assim que o rádio
//               estiver livre. A resposta é $TXOK,<ref> ou $TXERR,<ref>,<motivo>.
//  Heartbeat:   o modem manda $HB a cada 1 s; o Pi manda $HB também. Quem parar de ouvir
//               o outro por ~3,5 s acusa "sem enlace" (o Pi publica um alarme no MQTT,
//               o modem mostra na tela).
//
//  As linhas saem pela USB, pela UART dos pinos 47/48 e, opcionalmente, por Wi-Fi (UDP),
//  todas ao mesmo tempo. Formato completo: docs/enlace-modem-pi.md
// ============================================================================
#include <Arduino.h>
#include <esp_system.h>
#include <protocolo.h>   // só NET_ID e crc16: o modem não olha o conteúdo dos pacotes
#include <radio.h>
#include <tela.h>
#include <enlace.h>

#define FW_MODEM "modem-1.0"

// ---------- Configuração ----------
const uint32_t HB_MS          = 1000;   // heartbeat do modem para o Pi
const uint32_t PI_TIMEOUT_MS  = 3500;   // sem ouvir o Pi por isso = "sem enlace" na tela
const uint8_t  TAM_FILA_RX    = 8;
const uint8_t  TAM_FILA_TX    = 8;
const uint8_t  TAM_MAX_LORA   = 255;    // limite do SX1262

// ---------- Fila de recepção (callback do rádio -> loop) ----------
// O callback só copia; quem escreve na serial é o loop(). Assim o rádio volta a escutar
// na hora, sem esperar a serial.
struct QuadroRx {
  uint8_t  dados[TAM_MAX_LORA];
  uint8_t  tam;
  int16_t  rssi;
  int8_t   snr;
};
QuadroRx filaRx[TAM_FILA_RX];
uint8_t  rxIni = 0, rxQtd = 0;

// ---------- Fila de transmissão (Pi -> rádio) ----------
struct QuadroTx {
  uint16_t ref;            // número escolhido pelo Pi, devolvido no TXOK/TXERR
  uint8_t  dados[TAM_MAX_LORA];
  uint8_t  tam;
};
QuadroTx filaTx[TAM_FILA_TX];
uint8_t  txIni = 0, txQtd = 0;
bool     emVoo = false;    // um quadro do Pi está sendo transmitido agora
uint16_t refEmVoo = 0;

// ---------- Contadores (vão no $HB e na tela) ----------
uint32_t nRx = 0;          // número do próximo $RX (o Pi usa para descartar cópias que
                           // chegam por dois canais, ex.: UART e Wi-Fi)
uint32_t rxOk = 0, rxDescartados = 0, txOk = 0, txErro = 0;
int16_t  ultimoRssi = 0;
int8_t   ultimoSnr = 0;
uint32_t ultimoRxMs = 0;


// ============================================================================
//  Rádio
// ============================================================================
// Filtro mínimo, igual para qualquer tipo de pacote: 1º byte = NET_ID e os 2 últimos =
// CRC-16 dos anteriores (little-endian). Isso é "camada de enlace", não aplicação: vale para
// STATUS, COMANDO, ACK e para qualquer mensagem nova que o protocolo ganhar.
bool quadroDaNossaRede(const uint8_t *d, uint16_t tam) {
  if (tam < 3 || d[0] != NET_ID) return false;
  uint16_t crc = d[tam - 2] | (uint16_t)d[tam - 1] << 8;
  return crc == crc16(d, tam - 2);
}

void aoReceberRadio(const uint8_t *dados, uint16_t tamanho, int16_t rssi, int8_t snr) {
  if (tamanho > TAM_MAX_LORA || !quadroDaNossaRede(dados, tamanho) || rxQtd == TAM_FILA_RX) {
    rxDescartados++;
    return;
  }
  QuadroRx &q = filaRx[(rxIni + rxQtd) % TAM_FILA_RX];
  memcpy(q.dados, dados, tamanho);
  q.tam  = tamanho;
  q.rssi = rssi;
  q.snr  = snr;
  rxQtd++;
}

void aoTerminarTx(bool ok) {
  if (!emVoo) return;          // não era um quadro do Pi (não acontece hoje)
  emVoo = false;
  if (ok) {
    txOk++;
    enlaceEnviar("TXOK,%u", refEmVoo);
  } else {
    txErro++;
    enlaceEnviar("TXERR,%u,timeout", refEmVoo);
  }
}

void repassarRecebidos() {
  char hex[2 * TAM_MAX_LORA + 1];
  while (rxQtd) {
    QuadroRx &q = filaRx[rxIni];
    quadroParaHex(q.dados, q.tam, hex);
    enlaceEnviar("RX,%lu,%d,%d,%s", (unsigned long)nRx++, q.rssi, q.snr, hex);
    rxOk++;
    ultimoRssi = q.rssi;
    ultimoSnr  = q.snr;
    ultimoRxMs = millis();
    rxIni = (rxIni + 1) % TAM_FILA_RX;
    rxQtd--;
  }
}

void transmitirFila() {
  if (emVoo || txQtd == 0 || radioOcupado()) return;
  QuadroTx &q = filaTx[txIni];
  if (!radioEnviar(q.dados, q.tam)) return;   // ocupado: tenta na próxima volta
  emVoo = true;
  refEmVoo = q.ref;
  txIni = (txIni + 1) % TAM_FILA_TX;
  txQtd--;
}

// ============================================================================
//  Linhas do Pi
// ============================================================================
// $TX,<ref>,<hex>   ->  fila de transmissão
// $HB,<uptime_s>    ->  nada a fazer: o enlace já anotou que o Pi está vivo nesse canal
void aoReceberLinha(const LinhaRecebida &l) {
  if (strcmp(l.campos[0], "TX") == 0) {
    if (l.n < 3) return;
    uint16_t ref = (uint16_t)strtoul(l.campos[1], nullptr, 10);
    if (txQtd == TAM_FILA_TX) {
      enlaceEnviar("TXERR,%u,cheia", ref);
      return;
    }
    QuadroTx &q = filaTx[(txIni + txQtd) % TAM_FILA_TX];
    int tam = quadroDeHex(l.campos[2], q.dados, TAM_MAX_LORA);
    // Recusa o que não é da nossa rede: um Pi mal configurado não pode sair transmitindo lixo.
    if (tam < 3 || q.dados[0] != NET_ID) {
      enlaceEnviar("TXERR,%u,invalido", ref);
      return;
    }
    q.ref = ref;
    q.tam = (uint8_t)tam;
    txQtd++;
  }
}

// ============================================================================
//  Heartbeat e tela
// ============================================================================
// $HB,<uptime_s>,<rx_ok>,<rx_descartados>,<tx_ok>,<tx_erro>,<fila_tx>,<linhas_invalidas>
void enviarHeartbeat() {
  static uint32_t ultimo = 0;
  if (millis() - ultimo < HB_MS) return;
  ultimo = millis();
  enlaceEnviar("HB,%lu,%lu,%lu,%lu,%lu,%u,%lu",
               (unsigned long)(millis() / 1000), (unsigned long)rxOk,
               (unsigned long)rxDescartados, (unsigned long)txOk, (unsigned long)txErro,
               (unsigned)(txQtd + (emVoo ? 1 : 0)), (unsigned long)enlaceLinhasInvalidas());
}

bool piVivo(CanalEnlace c) {
  uint32_t t = enlaceUltimoPiMs(c);
  return t != 0 && millis() - t < PI_TIMEOUT_MS;
}

void desenharTela() {
  telaLimpar();
#ifdef ENLACE_WIFI
  telaLinha(0, "MODEM LoRa %02X  WiFi %s", NET_ID, enlaceWifiConectado() ? "ok" : "--");
#else
  telaLinha(0, "MODEM LoRa  rede %02X", NET_ID);
#endif

  // Linha 1: por quais canais o Pi está falando agora.
  char canais[32] = "";
  for (uint8_t c = 0; c < N_CANAIS; c++) {
    if (!enlaceCanalExiste((CanalEnlace)c) || !piVivo((CanalEnlace)c)) continue;
    strcat(canais, " ");
    strcat(canais, enlaceNomeCanal((CanalEnlace)c));
  }
  if (canais[0]) telaLinha(1, "Pi:%s", canais);
  else           telaLinha(1, "Pi: SEM ENLACE!");

  telaLinha(2, "RX %lu  desc %lu", (unsigned long)rxOk, (unsigned long)rxDescartados);
  telaLinha(3, "TX %lu  erro %lu  fila %u", (unsigned long)txOk, (unsigned long)txErro, txQtd);
  if (rxOk)
    telaLinha(4, "%ddBm %ddB  ha %lus", ultimoRssi, ultimoSnr,
              (unsigned long)((millis() - ultimoRxMs) / 1000));
  else
    telaLinha(4, "nenhum pacote ainda");
  telaMostrar();
}

// ============================================================================
void setup() {
  Serial.setRxBufferSize(1024);
  Serial.setTxBufferSize(1024);   // uma rajada de quadros não pode travar o loop()
  Serial.begin(ENLACE_BAUD);

  telaInit();
  telaLimpar();
  telaLinha(0, "Modem LoRa");
  telaLinha(1, "iniciando radio...");
  telaMostrar();

  radioInit(aoReceberRadio);
  radioAoTerminarTx(aoTerminarTx);
  enlaceInit(aoReceberLinha);

  // Linhas com '#' são só para quem olha o monitor serial; o Pi ignora.
  Serial.printf("\n# Modem LoRa %s pronto (rede 0x%02X). UART do Pi: RX=%d TX=%d\n",
                FW_MODEM, NET_ID, ENLACE_UART_RX, ENLACE_UART_TX);
  // $BOOT,<versao_enlace>,<fw>,<net_id>,<motivo_reset>: o Pi zera o que sabia do modem.
  enlaceEnviar("BOOT,%d,%s,%02X,%d", ENLACE_VERSAO, FW_MODEM, NET_ID, (int)esp_reset_reason());

  enableLoopWDT();   // loop() travado por ~5 s reinicia a placa (e o Pi recebe um $BOOT)
}

void loop() {
  radioProcessar();
  repassarRecebidos();
  enlaceProcessar();
  transmitirFila();
  enviarHeartbeat();
  if (telaHoraDeAtualizar(250)) desenharTela();
}
