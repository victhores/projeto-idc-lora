#include "radio.h"

/*
 * Como a API da Heltec funciona (vale ler com os exemplos abertos ao lado):
 *
 * 1. Você preenche um RadioEvents_t com ponteiros de função (TxDone, RxDone, ...).
 * 2. Quando o SX1262 termina algo, ele levanta o pino DIO1. A interrupção da biblioteca só
 *    marca uma flag.
 * 3. Os seus callbacks são chamados de dentro de Radio.IrqProcess(), que roda no loop().
 *    Ou seja, eles NÃO rodam em contexto de interrupção: dá para usar Serial, memcpy etc.
 *    sem 'volatile'. Por outro lado, se o loop() travar num delay() longo, nenhum evento é
 *    tratado. Por isso o loop dos dois firmwares não usa delay().
 *
 * O LoRa é half-duplex: ou transmite, ou escuta. A regra adotada aqui é simples:
 * o rádio fica SEMPRE escutando, sai só para transmitir e volta a escutar assim que a
 * transmissão termina (com sucesso ou timeout). Nos exemplos isso era feito com a flag
 * lora_idle; aqui ela virou 'transmitindo', e o resto do código só pergunta radioOcupado().
 */

static RadioEvents_t eventos;
static CallbackRx callbackUsuario = nullptr;
static CallbackTx callbackTx = nullptr;
static bool transmitindo = false;

static void escutar() {
  Radio.Rx(0);  // 0 = sem timeout; com rxContinuous=true fica em recepção contínua
}

static void aoTerminarTx() {
  transmitindo = false;
  escutar();
  if (callbackTx) callbackTx(true);
}

static void aoTimeoutTx() {
  transmitindo = false;
  Serial.println("# [radio] timeout de TX");
  escutar();
  if (callbackTx) callbackTx(false);
}

static void aoReceber(uint8_t *payload, uint16_t size, int16_t rssi, int8_t snr) {
  // 'payload' aponta para um buffer interno da biblioteca, que será sobrescrito no próximo
  // pacote. Quem recebe o callback precisa COPIAR os dados, não guardar o ponteiro.
  if (callbackUsuario) callbackUsuario(payload, size, rssi, snr);
  escutar();
}

static void aoErroRx() {
  // Pacote chegou com CRC de hardware inválido (ruído, colisão). Só descarta e segue.
  escutar();
}

void radioInit(CallbackRx aoReceberUsuario) {
  callbackUsuario = aoReceberUsuario;

  Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE);  // init da placa Heltec (igual aos exemplos)

  eventos.TxDone    = aoTerminarTx;
  eventos.TxTimeout = aoTimeoutTx;
  eventos.RxDone    = aoReceber;
  eventos.RxError   = aoErroRx;
  eventos.RxTimeout = aoErroRx;
  Radio.Init(&eventos);
  Radio.SetChannel(RF_FREQUENCY);

  // Diferente dos exemplos, cada placa configura TX E RX, porque nó e gateway fazem os dois.
  // O 'true' no meio é crcOn: o próprio rádio confere um CRC e descarta pacotes corrompidos.
  Radio.SetTxConfig(MODEM_LORA, TX_OUTPUT_POWER, 0, LORA_BANDWIDTH,
                    LORA_SPREADING_FACTOR, LORA_CODINGRATE,
                    LORA_PREAMBLE_LENGTH, LORA_FIX_LENGTH_PAYLOAD_ON,
                    true, 0, 0, LORA_IQ_INVERSION_ON, TX_TIMEOUT_MS);

  Radio.SetRxConfig(MODEM_LORA, LORA_BANDWIDTH, LORA_SPREADING_FACTOR,
                    LORA_CODINGRATE, 0, LORA_PREAMBLE_LENGTH,
                    LORA_SYMBOL_TIMEOUT, LORA_FIX_LENGTH_PAYLOAD_ON,
                    0, true, 0, 0, LORA_IQ_INVERSION_ON, true);

  escutar();
}

void radioProcessar() {
  Radio.IrqProcess();
}

bool radioOcupado() {
  return transmitindo;
}

bool radioEnviar(const void *dados, uint8_t tamanho) {
  if (transmitindo) return false;
  transmitindo = true;
  Radio.Standby();  // sai do modo RX antes de transmitir
  Radio.Send((uint8_t *)dados, tamanho);
  return true;
}

void radioAoTerminarTx(CallbackTx aoTerminar) {
  callbackTx = aoTerminar;
}

void radioPausar() {
  // Durante a OTA o loop() fica parado no download e ninguém chamaria Radio.IrqProcess().
  // Dormindo, o rádio não acumula pacotes nem gasta energia escutando à toa.
  transmitindo = false;
  Radio.Sleep();
}

void radioRetomar() {
  // Qualquer comando ao SX1262 depois do Sleep() acorda o chip (a lib da Heltec faz o
  // wake-up em SX126xCheckDeviceReady). Standby primeiro, depois volta a escutar.
  Radio.Standby();
  escutar();
}
