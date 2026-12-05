// ============================================================================
//  NÓ DE CAMPO: lê 4 DIs e 2 AIs, aciona 2 DOs, conversa com o gateway via LoRa.
//  A tela OLED mostra o estado local e o último TX/RX para depuração.
//  STATUS de mudança de DI é repetido até o gateway confirmar (MSG_ACK).
//  OTA: o gateway manda MSG_OTA pelo LoRa e o nó baixa a imagem por Wi-Fi (lib/ota).
// ============================================================================
#include <Arduino.h>
#include <esp_system.h>
#include <protocolo.h>
#include <pinos.h>
#include <radio.h>
#include <tela.h>
#include <ota_no.h>
#include "analogicas.h"

// Versão deste firmware. Vai no MSG_INFO a cada boot: suba a cada imagem gravada por OTA,
// para o painel mostrar qual versão cada nó está rodando.
#define FW_MAJOR 1
#define FW_MINOR 2
#define FW_PATCH 0

// ---------- Configuração ----------
// HEARTBEAT_MS e HEARTBEAT_JITTER ficam em protocolo.h (o gateway também usa).
const uint32_t BOOT_ATRASO_MAX   = 3000;   // espalha o BOOT de nós ligados juntos
const uint32_t INTERVALO_MIN_MS  = 300;    // nunca transmite eventos mais rápido que isso
const uint16_t BANDA_MORTA_MV    = 200;    // 2% de 10 000 mV (AI em mV do campo)
const uint32_t DEBOUNCE_MS       = 30;
const uint8_t  INFO_TENTATIVAS   = 6;      // INFO comum: desiste depois disso (gateway antigo)

// ---------- Estado do nó ----------
uint16_t nodeId;
uint16_t seq = 0;
uint8_t  estadoDO = 0;            // bits das saídas como estão AGORA nos pinos

// O que foi enviado por último. É contra isso que se decide "mudou?".
uint8_t  diEnviado = 0;
uint16_t aiEnviado[N_AI] = {0};
uint32_t ultimoEnvioMs = 0;

// Comando recebido: o callback só copia e levanta a flag; o loop() trata.
PacoteComando cmdRecebido;
bool temComando = false;

// Confirmação da mudança de DI. Enquanto espera, cada repetição é um STATUS novo
// (seq novo, estado atual), então o gateway publica o estado mais recente e a contagem
// de perdidos continua certa. Qualquer ACK entre o 1º e o último seq enviados vale.
bool     esperandoAck = false;
uint16_t seqAckPrimeiro = 0;      // 1º STATUS desta mudança de DI
uint32_t esperaAckMs = 0;         // espera atual (dobra a cada tentativa)
uint32_t prazoAckMs = 0;          // millis() em que vale repetir
uint16_t ackRecebido = 0;
bool     temAck = false;
uint16_t ultimoSeqDi = 0;         // último STATUS desta mudança de DI
uint32_t totalRepeticoes = 0;

// MSG_INFO (versão do firmware e andamento da OTA). Tem contador próprio, para não abrir
// buracos no seq do STATUS (o gateway contaria como perdidos), e é repetido até o
// MSG_ACK_INFO. As repetições levam o mesmo seq: é a mesma mensagem.
PacoteInfo infoMsg;
bool     infoPendente = false;
uint8_t  infoTentativas = 0;
uint32_t infoEsperaMs = 0, infoPrazoMs = 0;
uint16_t seqInfo = 0;
uint16_t ackInfoRecebido = 0;
bool     temAckInfo = false;

// Ordem de OTA recebida: o callback copia e o loop() trata.
PacoteOta otaRecebida;
bool temOta = false;

// Só para a tela
uint8_t  diAtual = 0;
uint16_t aiAtual[N_AI] = {0};
uint16_t ultimoSeqTx = 0;
uint8_t  ultimoMotivoTx = 0;
uint32_t totalTx = 0, totalCmd = 0;
int16_t  rssiCmd = 0;
int8_t   snrCmd = 0;


// ---------- Entradas digitais com debounce ----------
// Ativo = 1. Com INPUT_PULLUP e optoacoplador/contato puxando para GND, ativo lê LOW.
uint8_t lerEntradasDigitais() {
  static bool     primeira = true;
  static uint8_t  estavel = 0;      // último valor que passou no debounce (o que o resto vê)
  static uint8_t  ultimoBruto = 0;  // última leitura crua
  static uint32_t mudouEm = 0;      // quando a leitura crua mudou pela última vez

  uint8_t bruto = 0;
  for (uint8_t i = 0; i < N_DI; i++)
    if (digitalRead(PIN_DI[i]) == LOW) bruto |= 1 << i;

  if (primeira) {                   // no boot, aceita o estado atual direto (sem falso "mudou")
    primeira = false;
    estavel = ultimoBruto = bruto;
    return estavel;
  }

  if (bruto != ultimoBruto) {       // ainda balançando: reinicia a contagem
    ultimoBruto = bruto;
    mudouEm = millis();
  } else if (bruto != estavel && millis() - mudouEm >= DEBOUNCE_MS) {
    estavel = bruto;                // ficou parado DEBOUNCE_MS: aceita
  }
  return estavel;
}


// ---------- Aplicar comando do gateway ----------
void aplicarComando(uint8_t mascara, uint8_t valor) {
  mascara &= (1 << N_DO) - 1;       // ignora bits além das saídas que existem

  // Apaga os bits selecionados e escreve os novos; os não selecionados ficam como estão.
  estadoDO = (estadoDO & ~mascara) | (valor & mascara);

  for (uint8_t i = 0; i < N_DO; i++)
    digitalWrite(PIN_DO[i], ((estadoDO >> i) & 1) ? HIGH : LOW);
}


// ---------- Decidir se e por que transmitir ----------
static uint16_t diferenca(uint16_t a, uint16_t b) {
  return a > b ? a - b : b - a;     // sem abs(): a - b em unsigned "dá a volta"
}

static uint32_t sortearHeartbeat() {
  return HEARTBEAT_MS - HEARTBEAT_JITTER / 2 + random(HEARTBEAT_JITTER);  // 9..11 s
}

bool deveTransmitir(uint8_t di, const uint16_t ai_mv[N_AI], Motivo &motivo) {
  static uint32_t intervaloHeartbeat = sortearHeartbeat();

  // Limita a taxa: um sinal oscilando não pode tomar o canal de todos os nós.
  // Nada se perde: o estado continua diferente do enviado e sai assim que o prazo passa.
  if (millis() - ultimoEnvioMs < INTERVALO_MIN_MS) return false;

  if (di != diEnviado) {            // prioridade 1: evento digital
    motivo = MOT_MUDANCA_DI;
    return true;
  }
  if (esperandoAck) {               // repetindo a mudança de DI: ela já leva AI e serve de heartbeat
    if ((int32_t)(millis() - prazoAckMs) < 0) return false;
    motivo = MOT_MUDANCA_DI;
    return true;
  }
  for (uint8_t i = 0; i < N_AI; i++) {
    if (diferenca(ai_mv[i], aiEnviado[i]) >= BANDA_MORTA_MV) {  // prioridade 2: analógica
      motivo = MOT_MUDANCA_AI;
      return true;
    }
  }
  if (millis() - ultimoEnvioMs >= intervaloHeartbeat) {          // prioridade 3: heartbeat
    motivo = MOT_PERIODICO;
    intervaloHeartbeat = sortearHeartbeat();                      // sorteia o próximo
    return true;
  }
  return false;
}


// ---------- Encanamento ----------

// As analógicas vêm do ADS1115: ver analogicas.cpp (máquina de estados não bloqueante).
// Um ADS que cai faz ai_mv virar AI_ERRO; como a diferença para o último valor enviado
// é enorme, deveTransmitir() manda um MOT_MUDANCA_AI na hora, e a falha chega ao
// gateway sem código extra. O mesmo vale quando ele volta.

const char *textoAi(uint16_t v, char *buf) {
  if (v == AI_ERRO) strcpy(buf, "ERRO");
  else snprintf(buf, 8, "%u", v);
  return buf;
}

void enviarStatus(Motivo motivo, uint8_t di, const uint16_t ai_mv[N_AI]) {
  PacoteStatus p = {};
  p.cab.netId  = NET_ID;
  p.cab.versao = PROTO_VERSAO;
  p.cab.tipo   = MSG_STATUS;
  p.cab.nodeId = nodeId;
  p.cab.seq    = seq;
  p.motivo     = motivo;
  p.di         = di;
  p.dout       = estadoDO;
  for (uint8_t i = 0; i < N_AI; i++) p.ai_mv[i] = ai_mv[i];
  selarPacote(p);

  if (!radioEnviar(&p, sizeof(p))) return;  // rádio ocupado: tenta na próxima volta

  if (motivoPedeAck(motivo)) {
    bool repeticao = esperandoAck && di == diEnviado;
    if (repeticao) {
      totalRepeticoes++;
      esperaAckMs *= 2;
      if (esperaAckMs > ACK_ESPERA_MAX_MS) esperaAckMs = ACK_ESPERA_MAX_MS;
    } else {                                // mudança nova: recomeça a espera
      esperandoAck = true;
      seqAckPrimeiro = p.cab.seq;
      esperaAckMs = ACK_ESPERA_MS;
    }
    ultimoSeqDi = p.cab.seq;
    prazoAckMs = millis() + esperaAckMs + random(esperaAckMs / 4);  // espera irregular
  }

  seq++;                                    // só avança se saiu de fato
  diEnviado = di;
  for (uint8_t i = 0; i < N_AI; i++) aiEnviado[i] = ai_mv[i];
  ultimoEnvioMs = millis();
  ultimoSeqTx = p.cab.seq;
  ultimoMotivoTx = motivo;
  totalTx++;

  Serial.printf("TX seq=%u motivo=%u di=0x%X do=0x%X ai=[%u, %u]%s\n",
                p.cab.seq, motivo, di, estadoDO, ai_mv[0], ai_mv[1],
                esperandoAck ? " (espera ACK)" : "");
}

void aoReceber(const uint8_t *dados, uint16_t tamanho, int16_t rssi, int8_t snr) {
  // O nó também escuta os STATUS dos outros nós; por isso o filtro rigoroso.
  if (tamanho == sizeof(PacoteAck)) {    // ACK de STATUS ou de INFO (mesmo formato)
    PacoteAck a;
    memcpy(&a, dados, sizeof(a));
    if (a.cab.nodeId != nodeId || !crcValido(a)) return;
    if (cabecalhoValido(a.cab, MSG_ACK)) {
      ackRecebido = a.cab.seq;
      temAck = true;
    } else if (cabecalhoValido(a.cab, MSG_ACK_INFO)) {
      ackInfoRecebido = a.cab.seq;
      temAckInfo = true;
    }
    return;
  }
  if (tamanho == sizeof(PacoteOta)) {
    PacoteOta o;
    memcpy(&o, dados, sizeof(o));
    if (!cabecalhoValido(o.cab, MSG_OTA) || o.cab.nodeId != nodeId || !crcValido(o)) return;
    otaRecebida = o;
    temOta = true;
    return;
  }
  if (tamanho != sizeof(PacoteComando)) return;

  PacoteComando c;
  memcpy(&c, dados, sizeof(c));
  if (!cabecalhoValido(c.cab, MSG_COMANDO)) return;
  if (c.cab.nodeId != nodeId) return;
  if (!crcValido(c)) return;

  cmdRecebido = c;
  temComando = true;
  rssiCmd = rssi;
  snrCmd = snr;
}

// ---------- MSG_INFO ----------
void prepararInfo(EventoInfo evento, ErroOta erro, const uint8_t sha4[4]) {
  infoMsg = {};
  infoMsg.cab.netId  = NET_ID;
  infoMsg.cab.versao = PROTO_VERSAO;
  infoMsg.cab.tipo   = MSG_INFO;
  infoMsg.cab.nodeId = nodeId;
  infoMsg.cab.seq    = seqInfo++;
  infoMsg.evento     = evento;
  infoMsg.erro       = erro;
  infoMsg.fw[0] = FW_MAJOR; infoMsg.fw[1] = FW_MINOR; infoMsg.fw[2] = FW_PATCH;
  if (sha4) memcpy(infoMsg.sha, sha4, 4);
  selarPacote(infoMsg);
  infoPendente = true;
  infoTentativas = 0;
  infoEsperaMs = ACK_ESPERA_MS;
  infoPrazoMs = millis();
}

// Envia (ou repete) o INFO pendente quando chega a hora. true se transmitiu.
bool enviarInfoSeHora() {
  if (!infoPendente || (int32_t)(millis() - infoPrazoMs) < 0) return false;
  if (millis() - ultimoEnvioMs < INTERVALO_MIN_MS) return false;
  if (!radioEnviar(&infoMsg, sizeof(infoMsg))) return false;
  infoTentativas++;
  Serial.printf("TX INFO seq=%u evento=%u erro=%s fw=%u.%u.%u (tentativa %u)\n",
                infoMsg.cab.seq, infoMsg.evento, otaNomeErro(infoMsg.erro),
                FW_MAJOR, FW_MINOR, FW_PATCH, infoTentativas);
  // A imagem nova insiste até o fim do prazo de confirmação; os outros desistem.
  if (infoMsg.evento != INFO_OTA_NOVA && infoTentativas >= INFO_TENTATIVAS) {
    infoPendente = false;
    return true;
  }
  infoPrazoMs = millis() + infoEsperaMs + random(infoEsperaMs / 4);
  infoEsperaMs *= 2;
  if (infoEsperaMs > ACK_ESPERA_MAX_MS) infoEsperaMs = ACK_ESPERA_MAX_MS;
  return true;
}

// ---------- OTA ----------
void mostrarProgressoOta(uint8_t pct) {
  telaLimpar();
  telaLinha(0, "NO %04X  OTA", nodeId);
  telaLinha(1, "baixando por Wi-Fi");
  telaLinha(2, "%u %%", pct);
  telaMostrar();
  if (pct % 10 == 0) Serial.printf("OTA: %u%%\n", pct);
}

// Espera o rádio terminar a transmissão atual (no máximo 'ms').
void esperarRadio(uint32_t ms) {
  uint32_t t0 = millis();
  while (radioOcupado() && millis() - t0 < ms) {
    radioProcessar();
    feedLoopWDT();
    delay(1);
  }
}

void executarOta() {
  const PacoteOta &o = otaRecebida;
  // Repetição da ordem que gerou a imagem que já está rodando: nada a fazer.
  if (otaEhImagemPendente(o.sha256)) return;
  if (otaPendente()) {              // não empilha OTA sobre imagem ainda não confirmada
    prepararInfo(INFO_OTA_ERRO, OTA_ERRO_OCUPADO, o.sha256);
    return;
  }
  Serial.printf("OTA pedida: %lu bytes, sha %02x%02x%02x%02x...\n", (unsigned long)o.tamanho,
                o.sha256[0], o.sha256[1], o.sha256[2], o.sha256[3]);

  // Avisa que aceitou (uma vez só: se perder, o gateway repete a ordem e vê o resultado
  // pelo INFO do próximo boot) e espera a transmissão sair antes de ligar o Wi-Fi.
  PacoteInfo salvo = infoMsg;
  bool salvoPendente = infoPendente;
  prepararInfo(INFO_OTA_ACEITA, OTA_OK, o.sha256);
  infoPendente = false;
  esperarRadio(1000);
  radioEnviar(&infoMsg, sizeof(infoMsg));
  esperarRadio(1000);
  infoMsg = salvo;
  infoPendente = salvoPendente;

  ErroOta erro = otaBaixar(o, mostrarProgressoOta);
  if (erro == OTA_OK) {
    telaLimpar();
    telaLinha(0, "NO %04X  OTA", nodeId);
    telaLinha(1, "ok, reiniciando...");
    telaMostrar();
    Serial.println("OTA concluida: reiniciando na imagem nova");
    Serial.flush();
    delay(300);
    ESP.restart();
  }
  Serial.printf("OTA falhou: %s (segue na versao atual)\n", otaNomeErro(erro));
  prepararInfo(INFO_OTA_ERRO, erro, o.sha256);
  ultimoEnvioMs = millis() - HEARTBEAT_MS;   // manda um STATUS logo: o gateway viu o nó sumir
}

const char *motivoCurto(uint8_t m) {
  switch (m) {
    case MOT_PERIODICO:    return "HB";
    case MOT_MUDANCA_DI:   return "DI";
    case MOT_MUDANCA_AI:   return "AI";
    case MOT_RESPOSTA_CMD: return "CMD";
    case MOT_BOOT:         return "BOOT";
    default:               return "?";
  }
}

void desenharTela() {
  char bDI[N_DI + 1], bDO[N_DO + 1];
  uint32_t seg = (millis() - ultimoEnvioMs) / 1000;

  telaLimpar();
  telaLinha(0, "NO %04X v%u.%u.%u %s%s", nodeId, FW_MAJOR, FW_MINOR, FW_PATCH,
            radioOcupado() ? "TX" : "RX", otaPendente() ? " OTA?" : "");
  telaLinha(1, "DI %s   DO %s", telaBits(diAtual, N_DI, bDI), telaBits(estadoDO, N_DO, bDO));
  char a0[8], a1[8];
  telaLinha(2, "AI %s / %s mV", textoAi(aiAtual[0], a0), textoAi(aiAtual[1], a1));
  telaLinha(3, "TX #%u %s  ha %lus%s", ultimoSeqTx, motivoCurto(ultimoMotivoTx), seg,
            esperandoAck ? " ACK?" : "");
  if (totalCmd)
    telaLinha(4, "CMD %lu  %ddBm %ddB", totalCmd, rssiCmd, snrCmd);
  else
    telaLinha(4, "CMD nenhum ainda");
  telaMostrar();
}

void setup() {
  Serial.begin(115200);
  // Se o último reset foi do watchdog, fica registrado no log (RNF09 / RF17).
  Serial.printf("\nMotivo do reset: %d%s\n", (int)esp_reset_reason(),
                esp_reset_reason() == ESP_RST_TASK_WDT ? " (watchdog)" : "");

  Serial.printf("Firmware v%u.%u.%u\n", FW_MAJOR, FW_MINOR, FW_PATCH);
  // Imagem nova de OTA que já travou demais volta para a anterior aqui (reinicia).
  otaInicioBoot();

  // Bytes únicos do MAC ficam nos bits 32..47 (os baixos são o prefixo do fabricante).
  nodeId = (uint16_t)(ESP.getEfuseMac() >> 32);
  randomSeed(nodeId);
  // Contador do INFO começa sorteado: o gateway não confunde o INFO deste boot com o do boot anterior.
  seqInfo = (uint16_t)esp_random();

  for (uint8_t i = 0; i < N_DI; i++) pinMode(PIN_DI[i], INPUT_PULLUP);
  for (uint8_t i = 0; i < N_DO; i++) { pinMode(PIN_DO[i], OUTPUT); digitalWrite(PIN_DO[i], LOW); }

  telaInit();
  analogicasInit();
  telaLimpar();
  telaLinha(0, "No LoRa %04X", nodeId);
  telaLinha(1, "iniciando radio...");
  telaMostrar();

  radioInit(aoReceber);
  Serial.printf("\nNo LoRa iniciado, nodeId=%u (0x%04X)\n", nodeId, nodeId);

  // Vários nós na mesma régua ligam juntos e mandariam o BOOT no mesmo instante.
  // Como o randomSeed usa o nodeId, cada placa sorteia um atraso diferente.
  // (Aqui o delay() é aceitável: ainda não há nada para o loop tratar.)
  delay(random(BOOT_ATRASO_MAX));

  diAtual = lerEntradasDigitais();
  if (!analogicasEsperarPrimeiraLeitura(300))  // ~70 ms normalmente
    Serial.println("Aviso: BOOT vai sem analogicas (ADS1115 ausente?)");
  analogicasLer(aiAtual);
  enviarStatus(MOT_BOOT, diAtual, aiAtual);  // avisa o gateway que (re)ligou

  // Versão do firmware e, se for o caso, o resultado da OTA (sai no loop, logo depois do BOOT).
  uint8_t sha4[4];
  EventoInfo ev = otaEventoDoBoot(sha4);
  prepararInfo(ev, OTA_OK, sha4);

  // Watchdog (RNF09): se o loop() travar por mais de ~5 s, a placa reinicia sozinha.
  // O Arduino alimenta o watchdog a cada volta do loop(); por isso nada ali pode bloquear.
  enableLoopWDT();
}

void loop() {
  radioProcessar();
  analogicasProcessar();          // antes do 'return': o ADS continua convertendo durante o TX
  if (telaHoraDeAtualizar(250)) desenharTela();
  if (temAck) {
    temAck = false;
    // Vale o ACK de qualquer STATUS desta mudança de DI (do 1º ao último enviado).
    if (esperandoAck &&
        (uint16_t)(ackRecebido - seqAckPrimeiro) <= (uint16_t)(ultimoSeqDi - seqAckPrimeiro)) {
      esperandoAck = false;
      Serial.printf("ACK seq=%u\n", ackRecebido);
    }
  }
  if (temAckInfo) {
    temAckInfo = false;
    if (infoPendente && ackInfoRecebido == infoMsg.cab.seq) {
      infoPendente = false;
      Serial.printf("ACK INFO seq=%u\n", ackInfoRecebido);
      if (infoMsg.evento == INFO_OTA_NOVA) otaConfirmar();   // o gateway viu a imagem nova
    }
  }
  // Imagem nova que não conseguiu falar com o gateway no prazo: volta para a anterior.
  if (otaTempoEsgotado()) otaVoltar();
  if (radioOcupado()) return;

  diAtual = lerEntradasDigitais();
  analogicasLer(aiAtual);

  // Comando tem prioridade: aplica e responde na hora (a resposta é o ACK).
  // Aplicar o mesmo comando duas vezes dá o mesmo resultado, então reenvio é seguro.
  if (temComando) {
    temComando = false;
    totalCmd++;
    aplicarComando(cmdRecebido.mascara, cmdRecebido.valor);
    enviarStatus(MOT_RESPOSTA_CMD, diAtual, aiAtual);
    return;
  }
  if (temOta) {
    temOta = false;
    executarOta();
    return;
  }

  Motivo motivo;
  if (deveTransmitir(diAtual, aiAtual, motivo)) {
    enviarStatus(motivo, diAtual, aiAtual);
    return;
  }
  enviarInfoSeHora();
}
