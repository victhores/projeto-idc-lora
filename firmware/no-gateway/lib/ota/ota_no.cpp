#include "ota_no.h"
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <Update.h>
#include <Preferences.h>
#include <esp_ota_ops.h>
#include <mbedtls/sha256.h>
#include <mbedtls/version.h>

// mbedtls 2.x (core Arduino 2.x) usa os nomes *_ret; o 3.x (core 3.x), os nomes curtos.
#if MBEDTLS_VERSION_MAJOR < 3
#define sha256Inicio(c)        mbedtls_sha256_starts_ret(c, 0)
#define sha256Somar(c, d, n)   mbedtls_sha256_update_ret(c, d, n)
#define sha256Fim(c, s)        mbedtls_sha256_finish_ret(c, s)
#else
#define sha256Inicio(c)        mbedtls_sha256_starts(c, 0)
#define sha256Somar(c, d, n)   mbedtls_sha256_update(c, d, n)
#define sha256Fim(c, s)        mbedtls_sha256_finish(c, s)
#endif

// SSID, senha e IP do Pi: os mesmos do modem com Wi-Fi (include/wifi_segredos.h, fora do git).
#if __has_include("wifi_segredos.h")
#include "wifi_segredos.h"
#else
#warning "include/wifi_segredos.h nao existe: OTA vai usar os valores de exemplo"
#include "wifi_segredos_exemplo.h"
#endif
#ifndef OTA_PORTA
#define OTA_PORTA OTA_PORTA_PADRAO
#endif

// Caminhos para baixar a imagem, tentados em ordem (o primeiro que der certo vale):
//  1. Pela internet: Wi-Fi WIFI_SSID (ex.: hotspot do celular) e OTA_URL_BASE, o endereço
//     público do Pi (Tailscale Funnel, que publica /fw do lora-ponte). Só se OTA_URL_BASE existir.
//  2. Pela rede local: Wi-Fi OTA_LOCAL_SSID (ex.: IDC-OTA, o hotspot do próprio Pi) e
//     http://PI_IP:OTA_PORTA. Sem OTA_URL_BASE, este é o único caminho, com o WIFI_SSID.
// A integridade não depende do caminho: o nó confere o SHA-256 que veio pelo LoRa.
struct CaminhoOta {
  const char *ssid;
  const char *senha;
  const char *base;       // "https://..." (internet) ou nullptr (local: http://PI_IP:OTA_PORTA)
};
static const CaminhoOta CAMINHOS[] = {
#ifdef OTA_URL_BASE
  {WIFI_SSID, WIFI_SENHA, OTA_URL_BASE},
#ifdef OTA_LOCAL_SSID
  {OTA_LOCAL_SSID, OTA_LOCAL_SENHA, nullptr},
#endif
#else
  {WIFI_SSID, WIFI_SENHA, nullptr},
#endif
};

static const uint32_t WIFI_TIMEOUT_MS  = 20000;
// O watchdog do loop() é de ~5 s e o HTTPClient bloqueia sem alimentá-lo: as esperas de
// leitura ficam abaixo disso. A conexão (TCP + TLS pela internet) pode passar dos 5 s, por isso
// o watchdog fica pausado só durante o GET.
static const uint16_t HTTP_CONECTAR_MS = 5000;
static const uint16_t HTTP_TIMEOUT_MS  = 4000;    // sem nenhum byte por esse tempo = desiste
static const uint32_t DOWNLOAD_MAX_MS  = 180000;  // download inteiro
static const uint32_t TLS_HANDSHAKE_S  = 10;

// Chaves na NVS (namespace "ota")
//   pend  : bool  imagem nova rodando sem confirmação
//   boots : u8    boots da imagem nova sem confirmação
//   ant   : str   partição de antes da OTA (para onde voltar)
//   nova  : str   partição da imagem nova
//   sha   : 4 B   início do SHA-256 da OTA
//   volt  : bool  acabou de voltar: anunciar INFO_OTA_VOLTOU uma vez
static Preferences nvs;
static bool     pendente = false;
static uint8_t  shaPendente[4] = {0};
static bool     voltouAgora = false;
static uint8_t  shaVoltou[4] = {0};

void otaInicioBoot() {
  nvs.begin("ota", false);
  pendente = nvs.getBool("pend", false);
  nvs.getBytes("sha", shaPendente, sizeof(shaPendente));

  if (nvs.getBool("volt", false)) {           // reiniciou depois de voltar
    voltouAgora = true;
    memcpy(shaVoltou, shaPendente, 4);
    nvs.putBool("volt", false);
  }
  if (!pendente) return;

  const esp_partition_t *rodando = esp_ota_get_running_partition();
  String nova = nvs.getString("nova", "");
  if (nova != rodando->label) {
    // Não estamos na imagem nova (o bootloader já voltou sozinho, por exemplo).
    Serial.printf("OTA: esperava rodar %s, rodando %s: imagem nova descartada\n",
                  nova.c_str(), rodando->label);
    nvs.putBool("pend", false);
    pendente = false;
    voltouAgora = true;
    memcpy(shaVoltou, shaPendente, 4);
    return;
  }
  uint8_t boots = nvs.getUChar("boots", 0) + 1;
  nvs.putUChar("boots", boots);
  Serial.printf("OTA: imagem nova em %s, boot %u de %u sem confirmacao\n",
                rodando->label, boots, OTA_MAX_BOOTS_PENDENTE);
  if (boots >= OTA_MAX_BOOTS_PENDENTE) otaVoltar();
}

EventoInfo otaEventoDoBoot(uint8_t sha4[4]) {
  if (voltouAgora) { memcpy(sha4, shaVoltou, 4); return INFO_OTA_VOLTOU; }
  if (pendente)    { memcpy(sha4, shaPendente, 4); return INFO_OTA_NOVA; }
  memset(sha4, 0, 4);
  return INFO_BOOT;
}

bool otaPendente() { return pendente; }

void otaConfirmar() {
  if (!pendente) return;
  pendente = false;
  nvs.putBool("pend", false);
  nvs.putUChar("boots", 0);
  // Se o bootloader estiver com rollback ligado, avisa que a imagem é boa (senão, nada faz).
  esp_ota_mark_app_valid_cancel_rollback();
  Serial.println("OTA: imagem nova confirmada pelo gateway");
}

bool otaTempoEsgotado() {
  return pendente && millis() > OTA_CONFIRMAR_MS;
}

void otaVoltar() {
  String ant = nvs.getString("ant", "");
  const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_APP,
                                                      ESP_PARTITION_SUBTYPE_ANY, ant.c_str());
  nvs.putBool("pend", false);
  nvs.putUChar("boots", 0);
  pendente = false;
  if (p && esp_ota_set_boot_partition(p) == ESP_OK) {
    nvs.putBool("volt", true);
    nvs.end();
    Serial.printf("OTA: voltando para a imagem anterior (%s)\n", p->label);
    Serial.flush();
    esp_restart();
  }
  // Sem imagem anterior válida: melhor ficar nesta do que reiniciar para sempre.
  Serial.println("OTA: imagem anterior nao encontrada; fica a atual");
}

bool otaEhImagemPendente(const uint8_t sha[32]) {
  return pendente && memcmp(sha, shaPendente, 4) == 0;
}

// ---------------------------------------------------------------------------
static void desligarWifi() {
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
}

static ErroOta baixarEGravar(const PacoteOta &pedido, CallbackProgresso progresso,
                             const CaminhoOta &caminho) {
  // URL = <base>/fw/<sha256 em hex>.bin  (o servidor só entrega imagens aprovadas)
  char shaHex[65];
  for (uint8_t i = 0; i < 32; i++) sprintf(shaHex + 2 * i, "%02x", pedido.sha256[i]);
  char url[192];
  if (caminho.base) snprintf(url, sizeof(url), "%s/fw/%s.bin", caminho.base, shaHex);
  else snprintf(url, sizeof(url), "http://%s:%u/fw/%s.bin", PI_IP, (unsigned)OTA_PORTA, shaHex);
  Serial.printf("OTA: baixando %s (%lu bytes)\n", url, (unsigned long)pedido.tamanho);

  // HTTPS sem conferir o certificado: quem garante que a imagem é a certa é o SHA-256 que veio
  // pelo LoRa (uma imagem trocada no caminho é descartada). Declarado antes do HTTPClient, que
  // o usa até o end().
  WiFiClientSecure seguro;
  seguro.setInsecure();
  seguro.setHandshakeTimeout(TLS_HANDSHAKE_S);
  HTTPClient http;
  http.setConnectTimeout(HTTP_CONECTAR_MS);
  http.setTimeout(HTTP_TIMEOUT_MS);
  bool iniciou = caminho.base ? http.begin(seguro, url) : http.begin(url);
  if (!iniciou) return OTA_ERRO_HTTP;
  disableLoopWDT();                 // TCP + TLS podem passar dos ~5 s do watchdog
  int codigo = http.GET();
  enableLoopWDT();
  if (codigo != HTTP_CODE_OK) {
    Serial.printf("OTA: HTTP %d\n", codigo);
    http.end();
    return OTA_ERRO_HTTP;
  }
  int tamanho = http.getSize();
  if (tamanho <= 0 || (uint32_t)tamanho != pedido.tamanho) {
    http.end();
    return OTA_ERRO_TAMANHO;
  }
  const esp_partition_t *destino = esp_ota_get_next_update_partition(nullptr);
  if (!destino || !Update.begin(tamanho, U_FLASH)) {
    http.end();
    return OTA_ERRO_ESPACO;
  }

  mbedtls_sha256_context sha;
  mbedtls_sha256_init(&sha);
  sha256Inicio(&sha);                       // SHA-256 (não SHA-224)

  WiFiClient *s = http.getStreamPtr();
  static uint8_t buf[2048];
  uint32_t restante = tamanho, inicio = millis(), ultimoByte = millis();
  uint8_t ultimoPct = 255;
  ErroOta erro = OTA_OK;
  while (restante > 0) {
    feedLoopWDT();
    if (millis() - inicio > DOWNLOAD_MAX_MS) { erro = OTA_ERRO_TEMPO; break; }
    size_t disp = s->available();
    if (disp == 0) {
      if (!http.connected() || millis() - ultimoByte > HTTP_TIMEOUT_MS) {
        erro = OTA_ERRO_TEMPO;
        break;
      }
      delay(2);
      continue;
    }
    size_t n = s->readBytes(buf, min((size_t)min(disp, sizeof(buf)), (size_t)restante));
    if (n == 0) continue;
    ultimoByte = millis();
    sha256Somar(&sha, buf, n);
    if (Update.write(buf, n) != n) { erro = OTA_ERRO_GRAVACAO; break; }
    restante -= n;
    uint8_t pct = (uint8_t)(100ULL * (tamanho - restante) / tamanho);
    if (progresso && pct != ultimoPct) { ultimoPct = pct; progresso(pct); }
  }
  http.end();

  uint8_t calculado[32];
  sha256Fim(&sha, calculado);
  mbedtls_sha256_free(&sha);
  if (erro == OTA_OK && memcmp(calculado, pedido.sha256, 32) != 0) erro = OTA_ERRO_SHA;
  if (erro != OTA_OK) {
    Update.abort();
    return erro;
  }
  // end() confere o cabeçalho da imagem e a torna a partição de boot.
  if (!Update.end()) {
    Serial.printf("OTA: Update.end falhou: %s\n", Update.errorString());
    return OTA_ERRO_GRAVACAO;
  }

  // A partir daqui a próxima partida é na imagem nova, que precisa ser confirmada.
  nvs.putString("ant", esp_ota_get_running_partition()->label);
  nvs.putString("nova", destino->label);
  nvs.putBytes("sha", pedido.sha256, 4);
  nvs.putUChar("boots", 0);
  nvs.putBool("pend", true);
  Serial.printf("OTA: gravada em %s, SHA-256 confere\n", destino->label);
  return OTA_OK;
}

static bool conectarWifi(const char *ssid, const char *senha) {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(ssid, senha);
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED) {
    feedLoopWDT();
    if (millis() - t0 > WIFI_TIMEOUT_MS) return false;
    delay(100);
  }
  Serial.printf("OTA: Wi-Fi %s ok, IP %s\n", ssid, WiFi.localIP().toString().c_str());
  return true;
}

ErroOta otaBaixar(const PacoteOta &pedido, CallbackProgresso progresso) {
  if (pedido.tamanho == 0) return OTA_ERRO_TAMANHO;

  ErroOta erro = OTA_ERRO_WIFI;
  for (const CaminhoOta &c : CAMINHOS) {
    if (!conectarWifi(c.ssid, c.senha)) {
      Serial.printf("OTA: Wi-Fi %s nao conectou\n", c.ssid);
      erro = OTA_ERRO_WIFI;
    } else {
      erro = baixarEGravar(pedido, progresso, c);
      if (erro == OTA_OK) break;
      Serial.printf("OTA: caminho %s falhou (%s)\n", c.base ? c.base : "local", otaNomeErro(erro));
    }
    desligarWifi();
    delay(200);
  }
  desligarWifi();
  return erro;
}

const char *otaNomeErro(uint8_t erro) {
  switch (erro) {
    case OTA_OK:            return "ok";
    case OTA_ERRO_WIFI:     return "wifi";
    case OTA_ERRO_HTTP:     return "http";
    case OTA_ERRO_TAMANHO:  return "tamanho";
    case OTA_ERRO_ESPACO:   return "espaco";
    case OTA_ERRO_GRAVACAO: return "gravacao";
    case OTA_ERRO_SHA:      return "sha256";
    case OTA_ERRO_OCUPADO:  return "ocupado";
    case OTA_ERRO_TEMPO:    return "tempo";
    default:                return "?";
  }
}
