// ============================================================================
//  NÓ DE CAMPO: lê 4 DIs e 2 AIs, aciona 2 DOs, conversa com o gateway via LoRa.
//  A tela OLED mostra o estado local e o último TX/RX para depuração.
//  STATUS de mudança de DI é repetido até o gateway confirmar (MSG_ACK).
//  Atualização remota (OTA): o gateway manda MSG_OTA por LoRa, o nó baixa o .bin
//  pelo Wi-Fi (lib/ota_update) e informa versão e resultado com MSG_INFO.
//  Guia: docs/ota-firmware.md
//  Todo quadro LoRa sai e entra assinado (lib/protocolo/assinatura.h): sem a chave da rede,
//  ninguém se passa por este nó nem aciona as saídas dele pelo ar. Chave em include/chave_lora.h.
// ============================================================================
#include <Arduino.h>
#include <esp_system.h>
#include <protocolo.h>
#include <assinatura.h>
#include <pinos.h>
#include <radio.h>
#include <tela.h>
#include <ota_update.h>
#include "analogicas.h"

// ---------- Chave da assinatura ----------
// include/chave_lora.h (fora do git) tem a linha
//   #define CHAVE_LORA { 0x12, 0x34, ... 16 bytes ... }
// com os mesmos bytes do LORA_CHAVE do lora-ponte (/etc/lora-ponte.env). Modelo em
// include/chave_lora_exemplo.h. Sem o arquivo, compila com a chave de demonstração.
#if __has_include("chave_lora.h")
#include "chave_lora.h"
#else
#warning "Sem include/chave_lora.h: usando a chave de demonstracao (so serve para teste)"
#define CHAVE_LORA CHAVE_LORA_DEMO
#endif
static const uint8_t chaveLora[TAM_CHAVE] = CHAVE_LORA;

// Monta o quadro assinado e transmite. false se o rádio estiver ocupado.
template <typename T>
bool enviarAssinado(const T &p) {
  uint8_t q[tamanhoNoAr<T>()];
  size_t n = quadroFechar(p, chaveLora, q);
  return radioEnviar(q, n);
}

// ---------- Configuração ----------
// HEARTBEAT_MS e HEARTBEAT_JITTER ficam em protocolo.h (o gateway também usa).
const uint32_t BOOT_ATRASO_MAX   = 3000;   // espalha o BOOT de nós ligados juntos
const uint32_t INTERVALO_MIN_MS  = 300;    // nunca transmite eventos mais rápido que isso
const uint16_t BANDA_MORTA_MV    = 200;    // 2% de 10 000 mV (AI em mV do campo)
const uint32_t DEBOUNCE_MS       = 30;

// ---------- Estado do nó ----------
uint16_t nodeId;
uint16_t seq = 0;
uint8_t  estadoDO = 0;            // bits das saídas como estão AGORA nos pinos
uint32_t rxSemAssinatura = 0;     // quadros do nosso tamanho recusados pela assinatura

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
uint32_t totalRepeticoes = 0;

// Só para a tela
uint8_t  diAtual = 0;
uint16_t aiAtual[N_AI] = {0};
uint16_t ultimoSeqTx = 0;
uint8_t  ultimoMotivoTx = 0;
uint32_t totalTx = 0, totalCmd = 0;
int16_t  rssiCmd = 0;
int8_t   snrCmd = 0;

// ---------- Atualização remota (OTA) ----------
PacoteOta otaRecebido;            // como no comando: o callback copia, o loop() trata
bool     temOta = false;
int8_t   infoPendente = -1;       // EventoInfo esperando o rádio ficar livre (-1 = nenhum)
int16_t  infoErro = 0;            // vai junto com OTA_FALHOU
uint16_t seqInfo = 0;             // contador próprio: não mexe na contagem de perdidos do STATUS
uint32_t ultimoInfoMs = 0;
// Versão nova em teste: repete OTA_NOVO_BOOT (2, 4, 8... 30 s) até o gateway confirmar.
uint32_t inicioTesteMs = 0;
uint32_t esperaNovoBootMs = 0;
uint32_t prazoNovoBootMs = 0;
const uint32_t NOVO_BOOT_ESPERA_MAX_MS = 30000;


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

  if (!enviarAssinado(p)) return;          // rádio ocupado: tenta na próxima volta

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
  // quadroAbrirAssinado confere tamanho, CRC e assinatura: quadro de quem não tem a chave
  // morre aqui, antes de olhar o conteúdo.
  if (tamanho == tamanhoNoAr<PacoteAck>()) {
    PacoteAck a;
    if (!quadroAbrirAssinado(dados, tamanho, chaveLora, a)) { rxSemAssinatura++; return; }
    if (!cabecalhoValido(a.cab, MSG_ACK) || a.cab.nodeId != nodeId) return;
    ackRecebido = a.cab.seq;
    temAck = true;
    return;
  }
  if (tamanho == tamanhoNoAr<PacoteOta>()) {
    PacoteOta o;
    if (!quadroAbrirAssinado(dados, tamanho, chaveLora, o)) { rxSemAssinatura++; return; }
    if (!cabecalhoValido(o.cab, MSG_OTA) || o.cab.nodeId != nodeId) return;
    otaRecebido = o;
    temOta = true;
    return;
  }
  if (tamanho != tamanhoNoAr<PacoteComando>()) return;

  PacoteComando c;
  if (!quadroAbrirAssinado(dados, tamanho, chaveLora, c)) { rxSemAssinatura++; return; }
  if (!cabecalhoValido(c.cab, MSG_COMANDO)) return;
  if (c.cab.nodeId != nodeId) return;

  cmdRecebido = c;
  temComando = true;
  rssiCmd = rssi;
  snrCmd = snr;
}

// ---------- Atualização remota ----------

// INFO = versão do firmware + evento da OTA. Retorna false se o rádio estiver ocupado.
bool enviarInfo(uint8_t evento, int16_t erro) {
  PacoteInfo p = {};
  p.cab.netId  = NET_ID;
  p.cab.versao = PROTO_VERSAO;
  p.cab.tipo   = MSG_INFO;
  p.cab.nodeId = nodeId;
  p.cab.seq    = seqInfo;
  p.evento     = evento;
  VersaoFw v   = otaVersaoAtual();
  p.fw[0] = v.maior; p.fw[1] = v.menor; p.fw[2] = v.correcao;
  p.erro       = erro;
  selarPacote(p);
  if (!enviarAssinado(p)) return false;
  seqInfo++;
  ultimoInfoMs = millis();
  char t[12];
  Serial.printf("TX INFO evento=%u fw=%s erro=%d\n", evento, otaTextoVersao(v, t), erro);
  return true;
}

void pedirInfo(uint8_t evento, int16_t erro = 0) {
  infoPendente = evento;
  infoErro = erro;
}

void progressoOta(uint8_t porcento) {
  char t[12];
  telaLimpar();
  telaLinha(0, "NO %04X  ATUALIZANDO", nodeId);
  telaLinha(1, "para v%s", otaTextoVersao(otaVersaoPedida(), t));
  telaLinha(2, "baixando: %u%%", porcento);
  telaLinha(4, "nao desligue a placa");
  telaMostrar();
}

// Pedido do gateway (OTA_ATUALIZAR ou OTA_CONFIRMAR). Chamado com o rádio livre.
void tratarOta(const PacoteOta &o) {
  VersaoFw alvo = {o.versao[0], o.versao[1], o.versao[2]};
  char t[12];

  if (o.acao == OTA_CONFIRMAR) {
    // O gateway ouviu a versão nova: o caminho LoRa até o Pi funciona. Agora ela é definitiva.
    if (otaAguardandoConfirmacao() && alvo == otaVersaoAtual()) otaConfirmar();
    return;
  }
  if (o.acao != OTA_ATUALIZAR) return;

  Serial.printf("OTA pedida: v%s%s\n", otaTextoVersao(alvo, t),
                (o.flags & OTA_FLAG_FORCAR) ? " (forcada)" : "");
  if (otaAguardandoConfirmacao()) { pedirInfo(OTA_FALHOU, OTA_ERR_OCUPADO); return; }
  if (alvo == otaVersaoAtual() && !(o.flags & OTA_FLAG_FORCAR)) { pedirInfo(OTA_IGNORADO); return; }
  if (!otaConfigurada()) { pedirInfo(OTA_FALHOU, OTA_ERR_SEM_CONFIG); return; }

  // 1) Avisa o gateway e espera o pacote sair (o rádio só transmite com o loop rodando).
  enviarInfo(OTA_INICIANDO, 0);
  uint32_t t0 = millis();
  while (radioOcupado() && millis() - t0 < TX_TIMEOUT_MS + 500) { radioProcessar(); delay(1); }

  // 2) O download bloqueia o loop() por vários segundos: sem isso o watchdog reiniciaria.
  disableLoopWDT();
  radioPausar();
  for (uint8_t i = 0; i < N_DO; i++) digitalWrite(PIN_DO[i], LOW);  // saídas em estado seguro
  progressoOta(0);

  // 3) Se der certo, otaBaixarEInstalar() reinicia a placa e não volta.
  int16_t erro = otaBaixarEInstalar(alvo, progressoOta);

  // 4) Falhou: continua na versão atual, como se nada tivesse acontecido.
  aplicarComando((1 << N_DO) - 1, estadoDO);  // devolve as saídas como estavam
  radioRetomar();
  enableLoopWDT();
  pedirInfo(OTA_FALHOU, erro);
}

// Chamado a cada volta do loop() com o rádio livre: teste da versão nova, INFO periódico
// e envio do INFO pendente.
void processarInfo() {
  if (otaAguardandoConfirmacao()) {
    if (millis() - inicioTesteMs > OTA_PRAZO_CONFIRMAR_MS) otaDesfazer();  // não retorna
    if (infoPendente < 0 && (int32_t)(millis() - prazoNovoBootMs) >= 0) pedirInfo(OTA_NOVO_BOOT);
  } else if (infoPendente < 0 && millis() - ultimoInfoMs >= INFO_PERIODO_MS) {
    pedirInfo(INFO_PERIODICO);
  }

  if (infoPendente < 0) return;
  // Não atropela o próprio STATUS: espera o intervalo mínimo entre transmissões.
  if (millis() - ultimoEnvioMs < INTERVALO_MIN_MS) return;
  uint8_t evento = (uint8_t)infoPendente;
  if (!enviarInfo(evento, infoErro)) return;
  infoPendente = -1;
  infoErro = 0;

  if (evento == OTA_NOVO_BOOT) {
    if (otaAguardandoConfirmacao()) {
      esperaNovoBootMs = esperaNovoBootMs ? esperaNovoBootMs * 2 : 2000;
      if (esperaNovoBootMs > NOVO_BOOT_ESPERA_MAX_MS) esperaNovoBootMs = NOVO_BOOT_ESPERA_MAX_MS;
      prazoNovoBootMs = millis() + esperaNovoBootMs;
    } else {
      otaEsquecerPedido();         // BOOT_NOVO_OK (bootloader sem rollback): avisou, acabou
    }
  } else if (evento == OTA_ROLLBACK) {
    otaEsquecerPedido();
  }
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
  char v[12];
  telaLinha(0, "NO %04X v%s%s %s", nodeId, otaTextoVersao(otaVersaoAtual(), v),
            otaAguardandoConfirmacao() ? "?" : "", radioOcupado() ? "TX" : "RX");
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

  // Atualização remota: descobre se este boot é de uma versão nova em teste ou de um rollback.
  EstadoBoot boot = otaInit();
#ifdef OTA_TESTE_ROLLBACK
  // Firmware de teste (env node_teste_rollback): quebra de propósito quando chega por OTA,
  // para ver o ESP32 voltar sozinho para a versão anterior. Gravado pelo USB, roda normal.
  if (boot == BOOT_NOVO_PENDENTE) {
    Serial.println("OTA_TESTE_ROLLBACK: travando de proposito antes de confirmar");
    delay(2000);
    abort();
  }
#endif

  // Bytes únicos do MAC ficam nos bits 32..47 (os baixos são o prefixo do fabricante).
  nodeId = (uint16_t)(ESP.getEfuseMac() >> 32);
  randomSeed(nodeId);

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

  // Logo depois do BOOT vai um INFO com a versão (sai assim que o rádio terminar o BOOT).
  switch (boot) {
    case BOOT_NOVO_PENDENTE:
      inicioTesteMs = millis();
      pedirInfo(OTA_NOVO_BOOT);      // repete até o gateway mandar OTA_CONFIRMAR
      break;
    case BOOT_NOVO_OK:  pedirInfo(OTA_NOVO_BOOT); break;
    case BOOT_ROLLBACK: pedirInfo(OTA_ROLLBACK);  break;
    default:            pedirInfo(INFO_BOOT);     break;
  }

  // Watchdog (RNF09): se o loop() travar por mais de ~5 s, a placa reinicia sozinha.
  // O Arduino alimenta o watchdog a cada volta do loop(); por isso nada ali pode bloquear.
  enableLoopWDT();
}

void loop() {
  radioProcessar();
  analogicasProcessar();          // antes do 'return': o ADS continua convertendo durante o TX
  if (telaHoraDeAtualizar(250)) desenharTela();
  static uint32_t recusadosAvisados = 0;
  if (rxSemAssinatura != recusadosAvisados) {     // contador mexe no callback do rádio
    recusadosAvisados = rxSemAssinatura;
    Serial.printf("RX recusado: quadro sem a assinatura da rede (%lu ate agora)\n",
                  (unsigned long)recusadosAvisados);
  }
  if (temAck) {
    temAck = false;
    // Vale o ACK de qualquer STATUS desta mudança de DI (do 1º ao último enviado).
    if (esperandoAck &&
        (uint16_t)(ackRecebido - seqAckPrimeiro) <= (uint16_t)(ultimoSeqTx - seqAckPrimeiro)) {
      esperandoAck = false;
      Serial.printf("ACK seq=%u\n", ackRecebido);
    }
  }
  if (radioOcupado()) return;

  if (temOta) {                   // atualização remota: pode não voltar (reinicia na versão nova)
    temOta = false;
    tratarOta(otaRecebido);
    return;
  }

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

  Motivo motivo;
  if (deveTransmitir(diAtual, aiAtual, motivo)) {
    enviarStatus(motivo, diAtual, aiAtual);
    return;
  }
  processarInfo();                // INFO só quando não há STATUS para mandar
}
