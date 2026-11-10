#pragma once
#include <stdint.h>
#include <stddef.h>

#define PROTO_VERSAO 1
#define N_DI 4
#define N_DO 2
#define N_AI 2               // até 4 (canais do ADS1115)

// Valor reservado em ai_mv: "sensor sem leitura" (ADS1115 não responde).
// Leituras válidas são limitadas a AI_MAX_MV, então nunca colidem com ele.
#define AI_ERRO   0xFFFF
#define AI_MAX_MV 0xFFFE

// Temporização compartilhada: o nó usa para mandar o heartbeat, o gateway para
// saber quando um nó sumiu. Ficando aqui, os dois nunca discordam.
#define HEARTBEAT_MS      30000UL   // intervalo base do heartbeat
#define HEARTBEAT_JITTER   5000UL   // + 0..5 s aleatórios a cada envio
#define HEARTBEATS_OFFLINE 3        // perdeu 3 seguidos (no pior caso) -> offline

enum TipoMsg : uint8_t { MSG_STATUS = 1, MSG_COMANDO = 2 };
enum Motivo  : uint8_t { MOT_PERIODICO = 0, MOT_MUDANCA_DI = 1,
                         MOT_MUDANCA_AI = 2, MOT_RESPOSTA_CMD = 3, MOT_BOOT = 4 };

struct __attribute__((packed)) Cabecalho {
  uint8_t  versao;
  uint8_t  tipo;
  uint16_t nodeId;   // origem no status, destino no comando
  uint16_t seq;
};

struct __attribute__((packed)) PacoteStatus {
  Cabecalho cab;
  uint8_t  motivo;
  uint8_t  di;            // bits 0..3 = DI1..DI4
  uint8_t  dout;          // bits 0..1 = estado REAL de DO1..DO2
  uint16_t ai_mv[N_AI];   // milivolts após calibração
  uint16_t crc;
};
static_assert(sizeof(PacoteStatus) == 15, "PacoteStatus mudou");

struct __attribute__((packed)) PacoteComando {
  Cabecalho cab;
  uint8_t  mascara;       // quais saídas alterar
  uint8_t  valor;         // novo valor dessas saídas
  uint16_t crc;
};
static_assert(sizeof(PacoteComando) == 10, "PacoteComando mudou");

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

// Templates servem para qualquer struct que termine com o campo 'crc' (os dois pacotes).
// O CRC cobre todos os bytes ANTES dele, por isso sizeof(T) - 2.
template <typename T>
void selarPacote(T &p) {
  p.crc = crc16((const uint8_t *)&p, sizeof(T) - sizeof(p.crc));
}

template <typename T>
bool crcValido(const T &p) {
  return p.crc == crc16((const uint8_t *)&p, sizeof(T) - sizeof(p.crc));
}
