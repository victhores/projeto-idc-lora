#include "analogicas.h"
#include <Wire.h>
#include <ads1115.h>
#include <pinos.h>

/*
 * Máquina de estados (uma transição por chamada, cada chamada leva microssegundos):
 *
 *   DESCONECTADO --(a cada 2 s tenta achar o ADS)--> OCIOSO
 *   OCIOSO       --(dispara conversão do canal atual)--> CONVERTENDO
 *   CONVERTENDO  --(passou o tempo e o chip diz "pronto": acumula, troca de canal)--> OCIOSO
 *   qualquer erro de I2C ou timeout --> DESCONECTADO (valores viram AI_ERRO)
 *
 * Com 128 SPS e 4 amostras por média, cada canal ganha um valor novo a cada ~70 ms.
 * O conversor delta-sigma já faz uma média durante cada conversão de ~8 ms; a média de
 * 4 em cima disso tira o resto do ruído de um ambiente industrial.
 */

static const uint8_t  AMOSTRAS        = 4;
static const uint32_t TIMEOUT_CONV_US = 50000;
static const uint32_t RETENTATIVA_MS  = 2000;

enum Estado : uint8_t { DESCONECTADO, OCIOSO, CONVERTENDO };

static Ads1115  ads;
static Estado   estado = DESCONECTADO;
static uint8_t  canal = 0;               // índice em ADS_CANAL[]
static uint32_t inicioConvUs = 0;
static uint32_t ultimaTentativaMs = 0;
static int32_t  soma[N_AI];
static uint8_t  amostras[N_AI];
static uint16_t valor[N_AI];

static void zerarMedias() {
  for (uint8_t i = 0; i < N_AI; i++) { soma[i] = 0; amostras[i] = 0; }
}

static void falha(const char *motivo) {
  Serial.printf("ADS1115: %s -> valores marcados como erro\n", motivo);
  for (uint8_t i = 0; i < N_AI; i++) valor[i] = AI_ERRO;
  zerarMedias();
  estado = DESCONECTADO;
  ultimaTentativaMs = millis();
}

static bool conectar() {
  if (!ads.begin(Wire1, ADS_ENDERECO)) return false;
  ads.configurar(Ads1115::FS_4096, Ads1115::SPS_128);
  canal = 0;
  zerarMedias();
  estado = OCIOSO;
  Serial.printf("ADS1115 encontrado em 0x%02X\n", ADS_ENDERECO);
  return true;
}

void analogicasInit() {
  // Wire1 = segundo controlador I2C do ESP32-S3. O Wire (0) é da tela.
  // 100 kHz: o ADS aguenta 400 kHz, mas com fios de bancada, módulo solto ou pull-ups fracos
  // o barramento só fica confiável na velocidade padrão. Cada leitura continua levando < 1 ms.
  Wire1.begin(PIN_I2C_SDA, PIN_I2C_SCL, 100000);
  // Timeout de 20 ms: com 5 ms, uma falha no barramento caía no caminho de timeout do driver
  // I2C do core 3.x, suspeito do "Guru Meditation" visto na bancada (12/11/2026).
  Wire1.setTimeOut(20);

  for (uint8_t i = 0; i < N_AI; i++) valor[i] = AI_ERRO;
  if (!conectar()) falha("nao respondeu no endereco configurado");
}

void analogicasProcessar() {
  switch (estado) {
    case DESCONECTADO:
      // Tenta de novo de tempos em tempos (conector solto, placa trocada a quente...).
      if (millis() - ultimaTentativaMs >= RETENTATIVA_MS) {
        ultimaTentativaMs = millis();
        conectar();
      }
      return;

    case OCIOSO:
      if (!ads.iniciarConversao(ADS_CANAL[canal])) { falha("erro de I2C ao iniciar"); return; }
      inicioConvUs = micros();
      estado = CONVERTENDO;
      return;

    case CONVERTENDO: {
      uint32_t decorrido = micros() - inicioConvUs;
      if (decorrido < ads.tempoConversaoUs()) return;   // ainda nem vale perguntar

      int8_t pronta = ads.conversaoPronta();
      if (pronta < 0) { falha("erro de I2C ao consultar"); return; }
      if (pronta == 0) {
        if (decorrido > TIMEOUT_CONV_US) falha("conversao nao terminou");
        return;
      }

      int32_t mv;
      if (!ads.lerMilivolts(mv)) { falha("erro de I2C ao ler"); return; }
      if (mv < 0) mv = 0;                       // ruído perto de 0 V
      mv = lroundf(mv * AI_FATOR[canal]);       // mV no pino do ADS -> mV no borne (0..10 V)
      if (mv > AI_MAX_MV) mv = AI_MAX_MV;       // nunca colide com AI_ERRO

      soma[canal] += mv;
      if (++amostras[canal] >= AMOSTRAS) {
        valor[canal] = soma[canal] / amostras[canal];
        soma[canal] = 0;
        amostras[canal] = 0;
      }

      canal = (canal + 1) % N_AI;               // alterna os canais (round-robin)
      estado = OCIOSO;
      return;
    }
  }
}

void analogicasLer(uint16_t ai_mv[N_AI]) {
  for (uint8_t i = 0; i < N_AI; i++) ai_mv[i] = valor[i];
}

bool analogicasOk() {
  return estado != DESCONECTADO;
}

bool analogicasEsperarPrimeiraLeitura(uint32_t timeoutMs) {
  uint32_t t0 = millis();
  while (millis() - t0 < timeoutMs) {
    analogicasProcessar();
    bool todos = true;
    for (uint8_t i = 0; i < N_AI; i++) if (valor[i] == AI_ERRO) todos = false;
    if (todos) return true;
  }
  return false;
}
