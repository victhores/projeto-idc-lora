#pragma once
#include <stdint.h>
#include <stddef.h>

#define PROTO_VERSAO 2       // 2: entrou o net_id no cabeçalho e o ACK de STATUS
// Identifica a NOSSA rede: outros grupos podem usar a mesma frequência no laboratório.
// Pacote com outro net_id é descartado. Troque se outro grupo usar o mesmo valor.
#define NET_ID 0x42
#define N_DI 4
#define N_DO 2
#define N_AI 2               // até 4 (canais do ADS1115)

// Valor reservado em ai_mv: "sensor sem leitura" (ADS1115 não responde).
// Leituras válidas são limitadas a AI_MAX_MV, então nunca colidem com ele.
#define AI_ERRO   0xFFFF
#define AI_MAX_MV 0xFFFE

// Temporização compartilhada: o nó usa para mandar o heartbeat, o gateway para
// saber quando um nó sumiu. Ficando aqui, os dois nunca discordam.
// RF06: telemetria a cada 10 s com ±10 % aleatório (9..11 s), para dois nós
// ligados juntos não ficarem colidindo sempre.
#define HEARTBEAT_MS      10000UL   // intervalo médio do heartbeat
#define HEARTBEAT_JITTER   2000UL   // largura da faixa aleatória em torno do médio
#define HEARTBEAT_MAX_MS  (HEARTBEAT_MS + HEARTBEAT_JITTER / 2)  // pior caso entre dois envios
#define HEARTBEATS_OFFLINE 3        // RF09: perdeu 3 seguidos (no pior caso) -> offline

// STATUS de mudança de DI é repetido até o gateway confirmar (MSG_ACK).
// A espera dobra a cada tentativa (1 s, 2 s, 4 s...) até ACK_ESPERA_MAX_MS,
// para um gateway desligado não fazer o nó ocupar o canal sem parar.
#define ACK_ESPERA_MS       1000UL
#define ACK_ESPERA_MAX_MS   HEARTBEAT_MS

enum TipoMsg : uint8_t { MSG_STATUS = 1, MSG_COMANDO = 2, MSG_ACK = 3,
                         MSG_OTA = 4, MSG_INFO = 5, MSG_ACK_INFO = 6 };
enum Motivo  : uint8_t { MOT_PERIODICO = 0, MOT_MUDANCA_DI = 1,
                         MOT_MUDANCA_AI = 2, MOT_RESPOSTA_CMD = 3, MOT_BOOT = 4 };

struct __attribute__((packed)) Cabecalho {
  uint8_t  netId;    // NET_ID
  uint8_t  versao;
  uint8_t  tipo;
  uint16_t nodeId;   // origem no status, destino no comando e no ACK
  uint16_t seq;      // no ACK, é o seq do STATUS confirmado
};

struct __attribute__((packed)) PacoteStatus {
  Cabecalho cab;
  uint8_t  motivo;
  uint8_t  di;            // bits 0..3 = DI1..DI4
  uint8_t  dout;          // bits 0..1 = estado REAL de DO1..DO2
  uint16_t ai_mv[N_AI];   // milivolts após calibração
  uint16_t crc;
};
static_assert(sizeof(PacoteStatus) == 16, "PacoteStatus mudou");

struct __attribute__((packed)) PacoteComando {
  Cabecalho cab;
  uint8_t  mascara;       // quais saídas alterar
  uint8_t  valor;         // novo valor dessas saídas
  uint16_t crc;
};
static_assert(sizeof(PacoteComando) == 11, "PacoteComando mudou");

// Gateway -> nó: "recebi o seu STATUS de número cab.seq". Só para MOT_MUDANCA_DI.
struct __attribute__((packed)) PacoteAck {
  Cabecalho cab;
  uint16_t crc;
};
static_assert(sizeof(PacoteAck) == 9, "PacoteAck mudou");

// ---------- OTA (atualização remota do firmware do nó) ----------
// O arquivo .bin NÃO passa pelo LoRa: ~1 MB a SF7 seriam ~30 min com o canal 100 % ocupado
// (~2 dias respeitando 1 % de ocupação). O LoRa só leva a ordem:
//   1. gateway -> nó  MSG_OTA  : tamanho e SHA-256 da imagem aprovada no Pi
//   2. nó -> gateway  MSG_INFO : OTA_ACEITA (vai baixar) ou OTA_ERRO (com o código)
//   3. o nó liga o Wi-Fi e baixa <OTA_URL_BASE>/fw/<sha256>.bin (internet, HTTPS) ou, na
//      reserva local, http://<PI_IP>:<OTA_PORTA>/fw/<sha256>.bin (ver lib/ota); confere o
//      tamanho e o SHA-256 enquanto grava na partição livre e reinicia nela
//   4. no boot da imagem nova: MSG_INFO OTA_NOVA, repetido até o ACK do gateway. O ACK
//      confirma a imagem; sem ele (ou se ela travar 3 vezes no boot) o nó volta à anterior.
// Todo MSG_INFO é confirmado pelo gateway com MSG_ACK_INFO (formato do PacoteAck, cab.seq =
// seq do INFO). Tipo próprio porque o INFO tem contador próprio e os seq podem coincidir.
#define OTA_PORTA_PADRAO        8070
#define OTA_CONFIRMAR_MS        (5UL * 60 * 1000)  // imagem nova sem ACK por 5 min -> volta
#define OTA_MAX_BOOTS_PENDENTE  3                  // trava no boot 3 vezes -> volta

enum EventoInfo : uint8_t {
  INFO_BOOT       = 0,   // ligou normalmente (sem OTA pendente)
  INFO_OTA_ACEITA = 1,   // recebeu MSG_OTA e vai baixar
  INFO_OTA_ERRO   = 2,   // OTA falhou; 'erro' diz o porquê e o nó segue na versão atual
  INFO_OTA_NOVA   = 3,   // primeiro boot da imagem nova, aguardando confirmação
  INFO_OTA_VOLTOU = 4,   // a imagem nova não se confirmou: voltou para a anterior
};
enum ErroOta : uint8_t {
  OTA_OK = 0, OTA_ERRO_WIFI = 1, OTA_ERRO_HTTP = 2, OTA_ERRO_TAMANHO = 3,
  OTA_ERRO_ESPACO = 4, OTA_ERRO_GRAVACAO = 5, OTA_ERRO_SHA = 6, OTA_ERRO_OCUPADO = 7,
  OTA_ERRO_TEMPO = 8,
};

// Gateway -> nó: "atualize para esta imagem".
struct __attribute__((packed)) PacoteOta {
  Cabecalho cab;          // nodeId = destino
  uint32_t tamanho;       // bytes do .bin
  uint8_t  sha256[32];    // SHA-256 do .bin (também é o nome do arquivo no servidor)
  uint16_t crc;
};
static_assert(sizeof(PacoteOta) == 45, "PacoteOta mudou");

// Nó -> gateway: versão do firmware e andamento da OTA.
struct __attribute__((packed)) PacoteInfo {
  Cabecalho cab;          // nodeId = origem; seq = contador próprio do INFO (não o do STATUS)
  uint8_t  evento;        // EventoInfo
  uint8_t  erro;          // ErroOta (só em INFO_OTA_ERRO)
  uint8_t  fw[3];         // versão do firmware rodando: major, minor, patch
  uint8_t  sha[4];        // 4 primeiros bytes do SHA-256 da OTA a que se refere (0 se nenhuma)
  uint16_t crc;
};
static_assert(sizeof(PacoteInfo) == 18, "PacoteInfo mudou");

// Motivos de STATUS que o nó repete até receber o ACK.
inline bool motivoPedeAck(uint8_t motivo) { return motivo == MOT_MUDANCA_DI; }

// Confere o cabeçalho comum a todos os pacotes.
inline bool cabecalhoValido(const Cabecalho &c, uint8_t tipo) {
  return c.netId == NET_ID && c.versao == PROTO_VERSAO && c.tipo == tipo;
}

// ---------- CRC do protocolo ----------
// O rádio já confere um CRC próprio (crcOn=true em radio.cpp), que pega bits trocados no ar.
// Este aqui protege outra coisa: um pacote que chegou íntegro mas foi montado errado
// (struct de outra versão, bug ao preencher). Sai de graça e evita dor de cabeça.

// CRC-16/CCITT-FALSE (polinômio 0x1021, valor inicial 0xFFFF).
inline uint16_t crc16(const uint8_t *dados, size_t n) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < n; i++) {
    crc ^= (uint16_t)dados[i] << 8;
    for (uint8_t b = 0; b < 8; b++)
      crc = (crc & 0x8000) ? (crc << 1) ^ 0x1021 : (crc << 1);
  }
  return crc;
}

// Templates servem para qualquer struct que termine com o campo 'crc' (todos os pacotes).
// O CRC cobre todos os bytes ANTES dele, por isso sizeof(T) - 2.
template <typename T>
void selarPacote(T &p) {
  p.crc = crc16((const uint8_t *)&p, sizeof(T) - sizeof(p.crc));
}

template <typename T>
bool crcValido(const T &p) {
  return p.crc == crc16((const uint8_t *)&p, sizeof(T) - sizeof(p.crc));
}
