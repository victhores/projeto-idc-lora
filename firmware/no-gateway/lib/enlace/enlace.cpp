#include "enlace.h"
#include <stdarg.h>

#ifdef ENLACE_WIFI
#include <WiFi.h>
#include <WiFiUdp.h>
// SSID, senha e IP do Pi ficam fora do git. Copie include/wifi_segredos_exemplo.h para
// include/wifi_segredos.h e preencha.
#if __has_include("wifi_segredos.h")
#include "wifi_segredos.h"
#else
#warning "include/wifi_segredos.h nao existe: usando os valores de exemplo"
#include "wifi_segredos_exemplo.h"
#endif
#endif

static CallbackLinha callbackUsuario = nullptr;
static uint32_t ultimoPiMs[N_CANAIS] = {0, 0, 0};
static uint32_t linhasInvalidas = 0;

// Cada canal monta a sua linha separadamente: bytes de canais diferentes nunca se misturam.
struct Montador {
  char     buf[QUADRO_MAX_LINHA];
  uint16_t n = 0;
  bool     estourou = false;   // linha maior que o buffer: descarta até o próximo '\n'
};
static Montador montador[N_CANAIS];

static void tratarLinha(CanalEnlace canal, char *linha) {
  if (linha[0] != '$') return;            // debug, lixo do boot etc.
  LinhaRecebida l;
  l.canal = canal;
  l.n = quadroAbrir(linha, l.campos);
  if (l.n == 0) {
    linhasInvalidas++;
    return;
  }
  ultimoPiMs[canal] = millis();
  if (ultimoPiMs[canal] == 0) ultimoPiMs[canal] = 1;   // 0 significa "nunca"
  if (callbackUsuario) callbackUsuario(l);
}

static void receberByte(CanalEnlace canal, char c) {
  Montador &m = montador[canal];
  if (c == '\n') {
    if (!m.estourou) {
      m.buf[m.n] = '\0';
      tratarLinha(canal, m.buf);
    }
    m.n = 0;
    m.estourou = false;
    return;
  }
  if (m.n >= sizeof(m.buf) - 1) {
    m.estourou = true;
    return;
  }
  m.buf[m.n++] = c;
}

// ---------------------------------------------------------------------------
//  Wi-Fi (opcional)
// ---------------------------------------------------------------------------
#ifdef ENLACE_WIFI
static WiFiUDP udp;
static IPAddress ipPi;
static bool temIpPi = false;
static bool udpAberto = false;

static void wifiInit() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);          // sem economia de energia: latência menor e estável
  WiFi.setAutoReconnect(true);   // o próprio ESP32 tenta voltar se o roteador cair
  WiFi.begin(WIFI_SSID, WIFI_SENHA);
  temIpPi = ipPi.fromString(PI_IP);
}

static void wifiProcessar() {
  if (WiFi.status() != WL_CONNECTED) {
    udpAberto = false;
    return;
  }
  if (!udpAberto) {
    udp.begin(PI_PORTA);
    udpAberto = true;
  }
  // Cada datagrama traz uma ou mais linhas completas.
  int tam;
  while ((tam = udp.parsePacket()) > 0) {
    // Quem fala com o modem vira o destino das respostas. Assim, se o Pi trocar de IP
    // (DHCP), ele volta a receber assim que mandar o próximo heartbeat.
    ipPi = udp.remoteIP();
    temIpPi = true;
    while (udp.available()) receberByte(CANAL_WIFI, (char)udp.read());
    receberByte(CANAL_WIFI, '\n');       // garante o fim da última linha do datagrama
  }
}

static void wifiEnviar(const char *linha, size_t n) {
  if (!udpAberto || !temIpPi) return;
  udp.beginPacket(ipPi, PI_PORTA);
  udp.write((const uint8_t *)linha, n);
  udp.endPacket();
}
#endif

// ---------------------------------------------------------------------------
void enlaceInit(CallbackLinha aoReceber) {
  callbackUsuario = aoReceber;
  // Serial (USB) já foi iniciada pelo main.cpp. A UART1 vai para os pinos do Pi.
  Serial1.setRxBufferSize(1024);
  Serial1.setTxBufferSize(1024);
  Serial1.begin(ENLACE_BAUD, SERIAL_8N1, ENLACE_UART_RX, ENLACE_UART_TX);
#ifdef ENLACE_WIFI
  wifiInit();
#endif
}

void enlaceProcessar() {
  while (Serial.available())  receberByte(CANAL_USB,  (char)Serial.read());
  while (Serial1.available()) receberByte(CANAL_UART, (char)Serial1.read());
#ifdef ENLACE_WIFI
  wifiProcessar();
#endif
}

void enlaceEnviar(const char *fmt, ...) {
  char corpo[QUADRO_MAX_LINHA];
  va_list args;
  va_start(args, fmt);
  int n = vsnprintf(corpo, sizeof(corpo), fmt, args);
  va_end(args);
  if (n < 0 || n >= (int)sizeof(corpo)) return;

  char linha[QUADRO_MAX_LINHA + 8];
  size_t tam = quadroMontar(linha, sizeof(linha), corpo);
  if (!tam) return;
  Serial.write((const uint8_t *)linha, tam);
  Serial1.write((const uint8_t *)linha, tam);
#ifdef ENLACE_WIFI
  wifiEnviar(linha, tam);
#endif
}

bool enlaceCanalExiste(CanalEnlace c) {
#ifdef ENLACE_WIFI
  return c < N_CANAIS;
#else
  return c == CANAL_USB || c == CANAL_UART;
#endif
}

const char *enlaceNomeCanal(CanalEnlace c) {
  switch (c) {
    case CANAL_USB:  return "USB";
    case CANAL_UART: return "UART";
    case CANAL_WIFI: return "WiFi";
    default:         return "?";
  }
}

uint32_t enlaceUltimoPiMs(CanalEnlace c) { return c < N_CANAIS ? ultimoPiMs[c] : 0; }
uint32_t enlaceLinhasInvalidas() { return linhasInvalidas; }

bool enlaceWifiConectado() {
#ifdef ENLACE_WIFI
  return WiFi.status() == WL_CONNECTED;
#else
  return false;
#endif
}
