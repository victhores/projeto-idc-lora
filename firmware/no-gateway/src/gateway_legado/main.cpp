// ============================================================================
//  GATEWAY LEGADO (ambiente gateway_legado): versão validada em 10/11/2026, que controlava
//  a rede sozinha. Substituída pelo modem (src/gateway) + serviço lora-ponte no Pi.
//  Fica só para comparação na bancada.
//
//  GATEWAY para vários nós (saída por Serial)
//
//  LoRa -> Serial: cada PacoteStatus válido vira UMA linha de JSON.
//  Serial -> LoRa: {"node":1234,"do":[1,null]} entra numa fila e é reenviado
//                  até o nó confirmar (ou desistir após CMD_TENTATIVAS).
//  LoRa -> nó:     STATUS de mudança de DI recebe um ACK; sem ele o nó repete.
//
//  Linhas que o Node-RED recebe (todas JSON, uma por linha):
//    status:  {"node":..,"seq":..,"motivo":..,"di":[..],"do":[..],"ai_mv":[..],
//              "rssi":..,"snr":..,"perdidos":..}
//    evento:  {"node":..,"evento":"online"|"offline"|"cmd_ok"|"cmd_falhou","tentativas":..}
//  Para separar no Node-RED: tem a chave "evento"? é evento; senão, é status.
//
//  Linhas começando com '#' são debug (o Node-RED deve ignorar).
//  Digite "nos" no monitor serial para ver a tabela de nós.
// ============================================================================
#include <Arduino.h>
#include <ArduinoJson.h>
#include <esp_system.h>
#include <protocolo.h>
#include <radio.h>
#include <tela.h>

// ---------- Configuração ----------
const uint8_t  MAX_NOS        = 32;
const uint32_t OFFLINE_MS     = HEARTBEATS_OFFLINE * HEARTBEAT_MAX_MS;   // RF09: 3 períodos (~33 s)
const uint8_t  MAX_CMDS       = 8;
const uint8_t  CMD_TENTATIVAS = 3;
const uint32_t CMD_TIMEOUT_MS = 1500;   // + até 500 ms aleatórios entre tentativas

// ---------- Tabela de nós ----------
// Um registro por nó já ouvido. id == 0 marca posição livre.
struct InfoNo {
  uint16_t id;
  uint16_t ultimoSeq;
  uint32_t vistoMs;
  uint32_t recebidos;
  uint32_t perdidos;
  int16_t  rssi;
  int8_t   snr;
  bool     online;
};
InfoNo nos[MAX_NOS] = {};

// ---------- Fila de comandos ----------
// No máximo UM comando pendente por nó: um comando novo para o mesmo nó é
// mesclado ao pendente (o mais recente vence, bit a bit).
struct CmdPendente {
  bool     ativo;
  uint16_t node;
  uint8_t  mascara;
  uint8_t  valor;
  uint8_t  tentativas;   // 0 = ainda não transmitido
  uint32_t enviadoMs;
  uint32_t esperaMs;
};
CmdPendente fila[MAX_CMDS] = {};
uint16_t seqCmd = 0;

// ---------- ACKs a enviar ----------
// Fila pequena: o ACK sai assim que o rádio fica livre, antes dos comandos.
const uint8_t MAX_ACKS = 4;
struct AckPendente { uint16_t node; uint16_t seq; };
AckPendente filaAck[MAX_ACKS];
uint8_t nAcks = 0;

// ---------- Recepção ----------
// "Fila" de uma posição entre o callback e o loop(). Com vários nós continua bastando:
// o rádio só recebe um pacote por vez e o loop() trata cada um bem antes do próximo.
uint8_t  bufRx[64];
uint16_t tamRx;
int16_t  rssiRx;
int8_t   snrRx;
bool     temPacote = false;

// ---------- Só para a tela ----------
uint32_t totalOk = 0, totalDescartados = 0, totalPerdidos = 0;
PacoteStatus ultimo = {};
int16_t  ultimoRssi = 0;
int8_t   ultimoSnr = 0;
uint32_t ultimoRxMs = 0;


const char *nomeMotivo(uint8_t m) {
  switch (m) {
    case MOT_PERIODICO:    return "periodico";
    case MOT_MUDANCA_DI:   return "mudanca_di";
    case MOT_MUDANCA_AI:   return "mudanca_ai";
    case MOT_RESPOSTA_CMD: return "resposta_cmd";
    case MOT_BOOT:         return "boot";
    default:               return "desconhecido";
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

// ============================================================================
//  Saída JSON
// ============================================================================
void emitirEvento(uint16_t node, const char *evento, uint8_t tentativas = 0) {
  JsonDocument doc;
  doc["node"]   = node;
  doc["evento"] = evento;
  if (tentativas) doc["tentativas"] = tentativas;
  serializeJson(doc, Serial);
  Serial.println();
}

void publicarStatus(const PacoteStatus &p, int16_t rssi, int8_t snr, uint16_t perdidos) {
  JsonDocument doc;
  doc["node"]   = p.cab.nodeId;
  doc["seq"]    = p.cab.seq;
  doc["motivo"] = nomeMotivo(p.motivo);

  JsonArray di = doc["di"].to<JsonArray>();
  for (uint8_t i = 0; i < N_DI; i++) di.add((p.di >> i) & 1);

  JsonArray dout = doc["do"].to<JsonArray>();
  for (uint8_t i = 0; i < N_DO; i++) dout.add((p.dout >> i) & 1);

  JsonArray ai = doc["ai_mv"].to<JsonArray>();
  for (uint8_t i = 0; i < N_AI; i++) {
    if (p.ai_mv[i] == AI_ERRO) ai.add(nullptr);   // sensor sem leitura -> null, nunca 0 falso
    else ai.add(p.ai_mv[i]);
  }

  doc["rssi"]     = rssi;
  doc["snr"]      = snr;
  doc["perdidos"] = perdidos;   // pacotes deste nó perdidos desde o anterior

  serializeJson(doc, Serial);
  Serial.println();
}

// ============================================================================
//  Tabela de nós
// ============================================================================
InfoNo *acharNo(uint16_t id) {
  for (auto &n : nos)
    if (n.id == id) return &n;
  return nullptr;
}

InfoNo *criarNo(uint16_t id) {
  for (auto &n : nos) {
    if (n.id == 0) {
      n = {};
      n.id = id;
      return &n;
    }
  }
  return nullptr;   // tabela cheia
}

uint8_t contarNos(bool soOnline) {
  uint8_t c = 0;
  for (auto &n : nos)
    if (n.id && (!soOnline || n.online)) c++;
  return c;
}

// Atualiza o registro do nó. Retorna quantos pacotes se perderam desde o último,
// ou -1 se este for um duplicado (que então não é publicado).
int32_t atualizarTabela(const PacoteStatus &p, int16_t rssi, int8_t snr) {
  bool novo = false;
  InfoNo *n = acharNo(p.cab.nodeId);
  if (!n) {
    n = criarNo(p.cab.nodeId);
    novo = true;
  }
  if (!n) {
    Serial.printf("# tabela de nos cheia, node %u ignorado na contagem\n", p.cab.nodeId);
    return 0;
  }

  uint16_t perdidos = 0;
  if (!novo && p.motivo != MOT_BOOT) {   // BOOT zera o seq do nó: não é perda
    // Subtração em uint16_t: 2 - 65535 dá 3, certinho, mesmo na virada do contador.
    uint16_t salto = p.cab.seq - n->ultimoSeq;
    if (salto == 0) return -1;            // mesmo seq de novo: duplicado
    if (salto < 1000) perdidos = salto - 1;
    // salto enorme = o nó reiniciou e o BOOT dele se perdeu; não conta como perda
  }

  if (!n->online) {
    n->online = true;
    emitirEvento(n->id, "online");
  }
  n->ultimoSeq = p.cab.seq;
  n->vistoMs   = millis();
  n->recebidos++;
  n->perdidos += perdidos;
  n->rssi = rssi;
  n->snr  = snr;
  totalPerdidos += perdidos;
  return perdidos;
}

// Roda a cada 1 s: quem ficou mudo por OFFLINE_MS vira offline (avisa uma vez só).
void verificarOffline() {
  static uint32_t ultima = 0;
  if (millis() - ultima < 1000) return;
  ultima = millis();

  for (auto &n : nos) {
    if (n.id && n.online && millis() - n.vistoMs > OFFLINE_MS) {
      n.online = false;
      emitirEvento(n.id, "offline");
    }
  }
}

void listarNos() {
  Serial.printf("# %u nos (%u online), offline apos %lus sem sinal\n",
                contarNos(false), contarNos(true), (unsigned long)(OFFLINE_MS / 1000));
  Serial.println("#  id   on   seq     rx  perd  rssi  snr  visto");
  for (auto &n : nos) {
    if (!n.id) continue;
    Serial.printf("# %04X  %c  %5u  %5lu %5lu  %4d  %3d  %lus\n",
                  n.id, n.online ? 'S' : 'N', n.ultimoSeq,
                  (unsigned long)n.recebidos, (unsigned long)n.perdidos,
                  n.rssi, n.snr, (millis() - n.vistoMs) / 1000);
  }
}

// ============================================================================
//  Fila de comandos
// ============================================================================
void enfileirarComando(uint16_t node, uint8_t mascara, uint8_t valor) {
  CmdPendente *c = nullptr;
  for (auto &f : fila)
    if (f.ativo && f.node == node) { c = &f; break; }

  if (c) {
    // Já há um pendente para este nó: mescla. Bits novos sobrescrevem; os outros ficam.
    c->valor   = (c->valor & ~mascara) | (valor & mascara);
    c->mascara |= mascara;
    c->tentativas = 0;   // conteúdo mudou: transmite já e recomeça a contagem
  } else {
    for (auto &f : fila)
      if (!f.ativo) { c = &f; break; }
    if (!c) {
      Serial.println("# fila de comandos cheia");
      return;
    }
    *c = {};
    c->ativo   = true;
    c->node    = node;
    c->mascara = mascara;
    c->valor   = valor;
  }

  if (!acharNo(node)) Serial.printf("# aviso: node %u ainda nao foi ouvido\n", node);
}

void transmitirComando(CmdPendente &c) {
  PacoteComando p = {};
  p.cab.netId  = NET_ID;
  p.cab.versao = PROTO_VERSAO;
  p.cab.tipo   = MSG_COMANDO;
  p.cab.nodeId = c.node;       // no comando, nodeId é o DESTINO
  p.cab.seq    = seqCmd;
  p.mascara    = c.mascara;
  p.valor      = c.valor;
  selarPacote(p);

  if (!radioEnviar(&p, sizeof(p))) return;

  seqCmd++;
  c.tentativas++;
  c.enviadoMs = millis();
  c.esperaMs  = CMD_TIMEOUT_MS + random(500);  // espera irregular: não sincroniza com o nó
  Serial.printf("# cmd -> node %u mascara=0x%X valor=0x%X (tentativa %u/%u)\n",
                c.node, c.mascara, c.valor, c.tentativas, CMD_TENTATIVAS);
}

// Chamado a cada volta do loop: no máximo UMA transmissão por vez.
void processarFila() {
  if (radioOcupado()) return;
  for (auto &c : fila) {
    if (!c.ativo) continue;
    if (c.tentativas > 0 && millis() - c.enviadoMs < c.esperaMs) continue;  // aguardando
    if (c.tentativas >= CMD_TENTATIVAS) {
      emitirEvento(c.node, "cmd_falhou", c.tentativas);
      c.ativo = false;
      continue;
    }
    transmitirComando(c);
    return;
  }
}

// Qualquer status do nó confirma o comando se o 'dout' já mostra o pedido
// (nos bits da máscara). Funciona mesmo se a resposta se perder e só o heartbeat chegar.
void conferirComando(const PacoteStatus &p) {
  for (auto &c : fila) {
    if (!c.ativo || c.node != p.cab.nodeId || c.tentativas == 0) continue;
    if (((p.dout ^ c.valor) & c.mascara) == 0) {
      emitirEvento(c.node, "cmd_ok", c.tentativas);
      c.ativo = false;
    }
  }
}

uint8_t contarPendentes() {
  uint8_t n = 0;
  for (auto &c : fila) if (c.ativo) n++;
  return n;
}

// ============================================================================
//  ACK de STATUS
// ============================================================================
void enfileirarAck(uint16_t node, uint16_t seq) {
  for (uint8_t i = 0; i < nAcks; i++)
    if (filaAck[i].node == node) { filaAck[i].seq = seq; return; }  // fica só o mais novo
  if (nAcks < MAX_ACKS) filaAck[nAcks++] = {node, seq};
  // fila cheia: o nó repete o STATUS e o ACK sai na próxima vez
}

// Retorna true se transmitiu (o rádio fica ocupado até o fim do TX).
bool processarAcks() {
  if (nAcks == 0 || radioOcupado()) return false;
  PacoteAck a = {};
  a.cab.netId  = NET_ID;
  a.cab.versao = PROTO_VERSAO;
  a.cab.tipo   = MSG_ACK;
  a.cab.nodeId = filaAck[0].node;
  a.cab.seq    = filaAck[0].seq;
  selarPacote(a);
  if (!radioEnviar(&a, sizeof(a))) return false;
  for (uint8_t i = 1; i < nAcks; i++) filaAck[i - 1] = filaAck[i];
  nAcks--;
  return true;
}

// ============================================================================
//  Recepção LoRa
// ============================================================================
void aoReceber(const uint8_t *dados, uint16_t tamanho, int16_t rssi, int8_t snr) {
  if (tamanho > sizeof(bufRx)) return;
  memcpy(bufRx, dados, tamanho);
  tamRx = tamanho;
  rssiRx = rssi;
  snrRx = snr;
  temPacote = true;
}

void tratarPacote() {
  if (tamRx != sizeof(PacoteStatus)) {
    Serial.printf("# descartado: tamanho %u\n", tamRx);
    totalDescartados++;
    return;
  }
  PacoteStatus p;
  memcpy(&p, bufRx, sizeof(p));
  if (!cabecalhoValido(p.cab, MSG_STATUS)) {
    Serial.printf("# descartado: rede 0x%02X versao %u tipo %u\n",
                  p.cab.netId, p.cab.versao, p.cab.tipo);
    totalDescartados++;
    return;
  }
  if (!crcValido(p)) {
    Serial.printf("# descartado: CRC (node %u)\n", p.cab.nodeId);
    totalDescartados++;
    return;
  }

  // Confirma antes de olhar duplicados: se o nosso ACK se perdeu, o nó repete e
  // precisa de outro ACK, mesmo que o STATUS não seja publicado de novo.
  if (motivoPedeAck(p.motivo)) enfileirarAck(p.cab.nodeId, p.cab.seq);

  int32_t perdidos = atualizarTabela(p, rssiRx, snrRx);
  if (perdidos < 0) {
    Serial.printf("# duplicado: node %u seq %u\n", p.cab.nodeId, p.cab.seq);
    return;
  }
  publicarStatus(p, rssiRx, snrRx, perdidos);
  conferirComando(p);

  totalOk++;
  ultimo = p;
  ultimoRssi = rssiRx;
  ultimoSnr = snrRx;
  ultimoRxMs = millis();
}

// ============================================================================
//  Entrada Serial
// ============================================================================
// {"node":1234,"do":[1,null]}  (null = não mexer nessa saída)   ou   nos
void tratarLinha(String linha) {
  linha.trim();
  if (linha.length() == 0) return;
  if (linha == "nos") { listarNos(); return; }

  JsonDocument doc;
  if (deserializeJson(doc, linha)) {
    Serial.println("# JSON invalido");
    return;
  }
  uint16_t node = doc["node"] | 0;
  JsonArray d = doc["do"];
  if (node == 0 || d.isNull()) {
    Serial.println("# faltou \"node\" ou \"do\"");
    return;
  }

  uint8_t mascara = 0, valor = 0;
  for (uint8_t i = 0; i < N_DO && i < d.size(); i++) {
    if (d[i].isNull()) continue;
    mascara |= 1 << i;
    if (d[i].as<int>()) valor |= 1 << i;
  }
  if (mascara == 0) {
    Serial.println("# nenhuma saida para alterar");
    return;
  }
  enfileirarComando(node, mascara, valor);
}

void lerSerial() {
  static String linha;
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n') { tratarLinha(linha); linha = ""; }
    else if (ch != '\r') linha += ch;
  }
}

// ============================================================================
//  Tela
// ============================================================================
const char *textoAi(uint16_t v, char *buf) {
  if (v == AI_ERRO) strcpy(buf, "ERRO");
  else snprintf(buf, 8, "%u", v);
  return buf;
}

void desenharTela() {
  char bDI[N_DI + 1], bDO[N_DO + 1];

  telaLimpar();
  telaLinha(0, "GW  nos %u/%u  ok %lu", contarNos(true), contarNos(false), totalOk);
  if (totalOk == 0) {
    telaLinha(1, "aguardando nos...");
  } else {
    telaLinha(1, "%04X #%u %s %lus", ultimo.cab.nodeId, ultimo.cab.seq,
              motivoCurto(ultimo.motivo), (millis() - ultimoRxMs) / 1000);
    telaLinha(2, "DI %s  DO %s  %ddBm", telaBits(ultimo.di, N_DI, bDI),
              telaBits(ultimo.dout, N_DO, bDO), ultimoRssi);
    char a0[8], a1[8];
    telaLinha(3, "AI %s / %s mV", textoAi(ultimo.ai_mv[0], a0), textoAi(ultimo.ai_mv[1], a1));
  }
  telaLinha(4, "fila %u perd %lu desc %lu", contarPendentes(), totalPerdidos, totalDescartados);
  telaMostrar();
}

// ============================================================================
void setup() {
  Serial.begin(115200);
  // Sem randomSeed(): assim o random() do ESP32 usa o gerador por hardware.

  telaInit();
  telaLimpar();
  telaLinha(0, "Gateway LoRa");
  telaLinha(1, "iniciando radio...");
  telaMostrar();

  radioInit(aoReceber);
  Serial.printf("\n# Gateway LoRa pronto (rede 0x%02X, motivo do reset %d). Digite 'nos' para ver a tabela.\n",
                NET_ID, (int)esp_reset_reason());

  enableLoopWDT();   // RNF09: loop() travado por ~5 s reinicia a placa
}

void loop() {
  radioProcessar();
  if (temPacote) {
    temPacote = false;
    tratarPacote();
  }
  if (!processarAcks()) processarFila();   // ACK primeiro: o nó está esperando por ele
  verificarOffline();
  lerSerial();
  if (telaHoraDeAtualizar(250)) desenharTela();
}
