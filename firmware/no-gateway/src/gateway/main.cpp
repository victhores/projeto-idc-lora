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
//  OTA:         $OTA,<versao>,<flags> faz o modem baixar gateway-<versao>.bin pelo Wi-Fi
//               e reiniciar nela. A versão nova só fica se o Pi responder $OTAOK
//               (prova de que o enlace funciona); senão, volta para a anterior.
//               O modem informa com $INFO,<evento>,<fw>,<erro>. Ver docs/ota-firmware.md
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
#include <ota_update.h>   // versão (custom_fw_versao no platformio.ini) e atualização remota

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

// ---------- Atualização remota (OTA) ----------
bool     otaPedida = false;       // $OTA chegou: o loop() trata (pode não voltar)
VersaoFw otaAlvo = {0, 0, 0};
uint8_t  otaFlags = 0;
// Versão nova em teste: repete $INFO de NOVO_BOOT (2, 4, 8... 30 s) até o Pi mandar $OTAOK.
uint32_t inicioTesteMs = 0;
uint32_t esperaNovoBootMs = 0;
uint32_t prazoNovoBootMs = 0;
const uint32_t NOVO_BOOT_ESPERA_MAX_MS = 30000;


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
// $OTA,<versao>,<flags>  ->  atualizar o firmware do modem (tratado no loop)
// $OTAOK,<versao>   ->  o Pi ouviu a versão nova: ela vira definitiva
void aoReceberLinha(const LinhaRecebida &l) {
  if (strcmp(l.campos[0], "OTA") == 0) {
    if (l.n < 2 || !otaLerVersao(l.campos[1], otaAlvo)) return;
    otaFlags = l.n >= 3 ? (uint8_t)strtoul(l.campos[2], nullptr, 10) : 0;
    otaPedida = true;
    return;
  }
  if (strcmp(l.campos[0], "OTAOK") == 0) {
    VersaoFw v;
    if (l.n >= 2 && otaLerVersao(l.campos[1], v) && v == otaVersaoAtual()) otaConfirmar();
    return;
  }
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
//  Atualização remota
// ============================================================================
// $INFO,<evento>,<fw>,<erro>: mesmos eventos do MSG_INFO do nó (EventoInfo em protocolo.h).
void enviarInfo(uint8_t evento, int16_t erro = 0) {
  char v[12];
  enlaceEnviar("INFO,%u,%s,%d", evento, otaTextoVersao(otaVersaoAtual(), v), erro);
}

void progressoOta(uint8_t porcento) {
  char t[12];
  telaLimpar();
  telaLinha(0, "MODEM  ATUALIZANDO");
  telaLinha(1, "para v%s", otaTextoVersao(otaAlvo, t));
  telaLinha(2, "baixando: %u%%", porcento);
  telaLinha(4, "nao desligue a placa");
  telaMostrar();
}

void tratarOta() {
  char t[12];
  Serial.printf("# OTA pedida: v%s%s\n", otaTextoVersao(otaAlvo, t),
                (otaFlags & OTA_FLAG_FORCAR) ? " (forcada)" : "");
  if (otaAguardandoConfirmacao()) { enviarInfo(OTA_FALHOU, OTA_ERR_OCUPADO); return; }
  if (otaAlvo == otaVersaoAtual() && !(otaFlags & OTA_FLAG_FORCAR)) {
    enviarInfo(OTA_IGNORADO);
    return;
  }
  if (!otaConfigurada()) { enviarInfo(OTA_FALHOU, OTA_ERR_SEM_CONFIG); return; }

  enviarInfo(OTA_INICIANDO);
  Serial.flush();
  // Deixa terminar o quadro que estiver no ar (o Pi espera o TXOK dele).
  uint32_t t0 = millis();
  while (radioOcupado() && millis() - t0 < TX_TIMEOUT_MS + 500) { radioProcessar(); delay(1); }

  disableLoopWDT();               // o download bloqueia o loop() por vários segundos
  radioPausar();
  progressoOta(0);
  int16_t erro = otaBaixarEInstalar(otaAlvo, progressoOta);   // se der certo, não volta

  radioRetomar();
  enableLoopWDT();
  enviarInfo(OTA_FALHOU, erro);
#ifdef ENLACE_WIFI
  // O download desligou o Wi-Fi, que aqui também é canal do enlace. Reiniciar é o jeito mais
  // simples de deixar tudo como no boot (o Pi recebe $BOOT e segue normalmente).
  Serial.flush();
  delay(200);
  ESP.restart();
#endif
}

// Versão nova em teste: avisa o Pi até ele confirmar; sem confirmação a tempo, desfaz.
void processarTesteOta() {
  if (!otaAguardandoConfirmacao()) return;
  if (millis() - inicioTesteMs > OTA_PRAZO_CONFIRMAR_MS) otaDesfazer();   // não retorna
  if ((int32_t)(millis() - prazoNovoBootMs) < 0) return;
  enviarInfo(OTA_NOVO_BOOT);
  esperaNovoBootMs = esperaNovoBootMs ? esperaNovoBootMs * 2 : 2000;
  if (esperaNovoBootMs > NOVO_BOOT_ESPERA_MAX_MS) esperaNovoBootMs = NOVO_BOOT_ESPERA_MAX_MS;
  prazoNovoBootMs = millis() + esperaNovoBootMs;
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

  EstadoBoot boot = otaInit();
#ifdef OTA_TESTE_ROLLBACK
  if (boot == BOOT_NOVO_PENDENTE) {   // env gateway_teste_rollback: quebra de propósito
    Serial.println("# OTA_TESTE_ROLLBACK: travando de proposito antes de confirmar");
    delay(2000);
    abort();
  }
#endif

  telaInit();
  telaLimpar();
  telaLinha(0, "Modem LoRa");
  telaLinha(1, "iniciando radio...");
  telaMostrar();

  radioInit(aoReceberRadio);
  radioAoTerminarTx(aoTerminarTx);
  enlaceInit(aoReceberLinha);

  // Linhas com '#' são só para quem olha o monitor serial; o Pi ignora.
  char fw[12];
  otaTextoVersao(otaVersaoAtual(), fw);
  Serial.printf("\n# Modem LoRa %s pronto (rede 0x%02X). UART do Pi: RX=%d TX=%d\n",
                fw, NET_ID, ENLACE_UART_RX, ENLACE_UART_TX);
  // $BOOT,<versao_enlace>,<fw>,<net_id>,<motivo_reset>: o Pi zera o que sabia do modem.
  enlaceEnviar("BOOT,%d,%s,%02X,%d", ENLACE_VERSAO, fw, NET_ID, (int)esp_reset_reason());

  switch (boot) {
    case BOOT_NOVO_PENDENTE: inicioTesteMs = millis(); break;   // processarTesteOta() avisa
    case BOOT_NOVO_OK:  enviarInfo(OTA_NOVO_BOOT); otaEsquecerPedido(); break;
    case BOOT_ROLLBACK: enviarInfo(OTA_ROLLBACK);  otaEsquecerPedido(); break;
    default:            enviarInfo(INFO_BOOT);     break;
  }

  enableLoopWDT();   // loop() travado por ~5 s reinicia a placa (e o Pi recebe um $BOOT)
}

void loop() {
  radioProcessar();
  repassarRecebidos();
  enlaceProcessar();
  transmitirFila();
  enviarHeartbeat();
  processarTesteOta();
  if (otaPedida) {
    otaPedida = false;
    tratarOta();
  }
  if (telaHoraDeAtualizar(250)) desenharTela();
}
