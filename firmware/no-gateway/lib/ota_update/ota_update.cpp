#include "ota_update.h"

#include <WiFi.h>
#include <HTTPUpdate.h>
#include <Preferences.h>
#include <esp_ota_ops.h>
#include <stdio.h>

// Os códigos OTA_ERR_* ficam no protocolo (o gateway também precisa deles).
#include <protocolo.h>

// ---------- Configuração da rede e do servidor ----------
// wifi_segredos.h fica fora do git. Sem ele o firmware compila, mas a OTA responde
// OTA_ERR_SEM_CONFIG. O env:node passa -Iinclude para esta lib enxergar o arquivo.
#if __has_include(<wifi_segredos.h>)
  #include <wifi_segredos.h>
  #define OTA_TEM_CONFIG 1
  #ifndef OTA_PORTA
    #define OTA_PORTA 8070     // a mesma do OTA_PORTA em /etc/lora-ponte.env
  #endif
  #ifndef OTA_URL_BASE
    // Por padrão, o servidor do Pi (o mesmo PI_IP do canal Wi-Fi do modem).
    #define OTA_STR2(x) #x
    #define OTA_STR(x) OTA_STR2(x)
    #define OTA_URL_BASE "http://" PI_IP ":" OTA_STR(OTA_PORTA)
  #endif
#else
  #define OTA_TEM_CONFIG 0
#endif

// Nome do arquivo no servidor: <OTA_NOME>-<versão>.bin ("node" ou "gateway").
#ifndef OTA_NOME
  #define OTA_NOME "node"
#endif

#ifndef FW_VERSAO
  #define FW_VERSAO "0.0.0"   // defina no platformio.ini: -DFW_VERSAO=\"1.0.0\"
#endif

static const uint32_t WIFI_ESPERA_MS   = 15000;   // tempo máximo para conectar
static const char    *NVS_ESPACO       = "ota";
static const char    *NVS_CHAVE_ALVO   = "alvo";  // versão pedida, empacotada em 24 bits

static EstadoBoot estadoBoot = BOOT_NORMAL;
static VersaoFw   versaoPedida = {0, 0, 0};
static bool       aguardando = false;

// ---------- O core decide sozinho? Não: quem decide é o main.cpp ----------
// Por padrão, o core Arduino marca a versão nova como boa já no initArduino(), antes do
// setup(). Isso tornaria o rollback inútil: um firmware que sobe mas não fala LoRa ficaria
// instalado. Devolvendo true aqui, a decisão fica para otaConfirmar()/otaDesfazer().
// (O core declara esta função 'weak' em C; esta definição substitui a dele.)
extern "C" bool verifyRollbackLater() { return true; }


// ---------- Versões ----------
static uint32_t empacotar(const VersaoFw &v) {
  return ((uint32_t)v.maior << 16) | ((uint32_t)v.menor << 8) | v.correcao;
}

static VersaoFw desempacotar(uint32_t x) {
  return VersaoFw{(uint8_t)(x >> 16), (uint8_t)(x >> 8), (uint8_t)x};
}

bool otaLerVersao(const char *texto, VersaoFw &v) {
  unsigned a, b, c;
  char sobra;
  if (sscanf(texto, "%u.%u.%u%c", &a, &b, &c, &sobra) != 3) return false;
  if (a > 255 || b > 255 || c > 255) return false;
  v = VersaoFw{(uint8_t)a, (uint8_t)b, (uint8_t)c};
  return true;
}

const char *otaTextoVersao(const VersaoFw &v, char *buf) {
  snprintf(buf, 12, "%u.%u.%u", v.maior, v.menor, v.correcao);
  return buf;
}

VersaoFw otaVersaoAtual() {
  static VersaoFw v;
  static bool lida = false;
  if (!lida) {
    if (!otaLerVersao(FW_VERSAO, v)) v = VersaoFw{0, 0, 0};
    lida = true;
  }
  return v;
}

bool otaConfigurada() { return OTA_TEM_CONFIG; }


// ---------- Pedido gravado na NVS ----------
// Gravado ANTES de baixar, lido no boot seguinte. É o que permite ao firmware dizer ao
// gateway "voltei para a versão anterior" depois de um rollback: o bootloader não avisa.
static bool lerPedido(VersaoFw &v) {
  Preferences p;
  if (!p.begin(NVS_ESPACO, true)) return false;   // ainda não existe: nenhum pedido
  bool tem = p.isKey(NVS_CHAVE_ALVO);
  if (tem) v = desempacotar(p.getUInt(NVS_CHAVE_ALVO, 0));
  p.end();
  return tem;
}

static void gravarPedido(const VersaoFw &v) {
  Preferences p;
  p.begin(NVS_ESPACO, false);
  p.putUInt(NVS_CHAVE_ALVO, empacotar(v));
  p.end();
}

void otaEsquecerPedido() {
  Preferences p;
  if (p.begin(NVS_ESPACO, false)) {
    p.remove(NVS_CHAVE_ALVO);
    p.end();
  }
}


// ---------- Estado no boot ----------
EstadoBoot otaInit() {
  const esp_partition_t *rodando = esp_ota_get_running_partition();
  esp_ota_img_states_t estado = ESP_OTA_IMG_UNDEFINED;
  bool emTeste = esp_ota_get_state_partition(rodando, &estado) == ESP_OK &&
                 estado == ESP_OTA_IMG_PENDING_VERIFY;

  bool temPedido = lerPedido(versaoPedida);
  VersaoFw atual = otaVersaoAtual();

  if (emTeste) {
    // Acabou de subir uma imagem nova. Mesmo sem pedido na NVS (gravada pelo USB logo
    // depois de uma OTA, por exemplo), ela precisa ser confirmada.
    estadoBoot = BOOT_NOVO_PENDENTE;
    aguardando = true;
    if (!temPedido) versaoPedida = atual;
  } else if (temPedido && versaoPedida == atual) {
    // Versão nova rodando, mas o bootloader não fez o teste (sem rollback habilitado).
    estadoBoot = BOOT_NOVO_OK;
  } else if (temPedido) {
    // Tinha pedido outra versão e estamos na antiga: a nova falhou no teste.
    estadoBoot = BOOT_ROLLBACK;
  } else {
    estadoBoot = BOOT_NORMAL;
  }

  char a[12], b[12];
  Serial.printf("[ota] firmware %s na particao %s, estado do boot: %d (pedida %s)\n",
                otaTextoVersao(atual, a), rodando ? rodando->label : "?", (int)estadoBoot,
                temPedido ? otaTextoVersao(versaoPedida, b) : "-");
  return estadoBoot;
}

EstadoBoot otaEstadoBoot() { return estadoBoot; }
VersaoFw otaVersaoPedida() { return versaoPedida; }
bool otaAguardandoConfirmacao() { return aguardando; }

void otaConfirmar() {
  if (!aguardando) return;
  esp_err_t err = esp_ota_mark_app_valid_cancel_rollback();
  Serial.printf("[ota] versao confirmada (rollback cancelado): %s\n", esp_err_to_name(err));
  aguardando = false;
  otaEsquecerPedido();
}

void otaDesfazer() {
  Serial.println("[ota] versao nova sem confirmacao: voltando para a anterior");
  Serial.flush();
  // O pedido fica na NVS de propósito: a versão antiga vai ler e avisar BOOT_ROLLBACK.
  esp_ota_mark_app_invalid_rollback_and_reboot();
  // Só chega aqui se não houver versão anterior válida (ex.: gravada só pelo USB).
  Serial.println("[ota] sem versao anterior para voltar; reiniciando");
  Serial.flush();
  ESP.restart();
}


// ---------- Download e gravação ----------
static void desligarWifi() {
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
}

int16_t otaBaixarEInstalar(const VersaoFw &alvo, CallbackProgresso progresso) {
#if !OTA_TEM_CONFIG
  (void)alvo; (void)progresso;
  Serial.println("[ota] sem include/wifi_segredos.h: OTA desligada neste firmware");
  return OTA_ERR_SEM_CONFIG;
#else
  if (esp_ota_get_next_update_partition(nullptr) == nullptr) {
    Serial.println("[ota] tabela de particoes sem app1 (OTA)");
    return OTA_ERR_SEM_ESPACO;
  }

  char v[12];
  char url[160];
  snprintf(url, sizeof url, "%s/" OTA_NOME "-%s.bin", OTA_URL_BASE, otaTextoVersao(alvo, v));

  Serial.printf("[ota] conectando no Wi-Fi '%s'...\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_SENHA);
  uint32_t inicio = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - inicio < WIFI_ESPERA_MS) delay(100);
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[ota] Wi-Fi nao conectou");
    desligarWifi();
    return OTA_ERR_WIFI;
  }
  Serial.printf("[ota] Wi-Fi ok (%s, %d dBm). Baixando %s\n",
                WiFi.localIP().toString().c_str(), WiFi.RSSI(), url);

  // Grava o pedido ANTES: se a placa reiniciar no meio, o próximo boot sabe o que houve.
  gravarPedido(alvo);

  static CallbackProgresso cbProgresso;
  cbProgresso = progresso;
  httpUpdate.onProgress([](int feito, int total) {
    static int ultimo = -1;
    int pc = total > 0 ? (int)((int64_t)feito * 100 / total) : 0;
    if (pc != ultimo && pc % 5 == 0) {
      ultimo = pc;
      Serial.printf("[ota] %d%% (%d/%d bytes)\n", pc, feito, total);
      if (cbProgresso) cbProgresso((uint8_t)pc);
    }
  });
  httpUpdate.rebootOnUpdate(false);   // reinicia aqui embaixo, depois de desligar o Wi-Fi
#ifdef LED_BUILTIN
  httpUpdate.setLedPin(LED_BUILTIN, HIGH);  // LED da placa pisca durante a gravação
#endif

  WiFiClient cliente;
  // A versão atual vai no cabeçalho x-ESP32-version (aparece no log do servidor).
  t_httpUpdate_return r = httpUpdate.update(cliente, url, otaTextoVersao(otaVersaoAtual(), v));

  if (r == HTTP_UPDATE_OK) {
    Serial.println("[ota] gravado e verificado. Reiniciando na versao nova...");
    desligarWifi();
    Serial.flush();
    ESP.restart();
  }

  int erro = httpUpdate.getLastError();
  Serial.printf("[ota] falhou (%d): %s\n", erro, httpUpdate.getLastErrorString().c_str());
  otaEsquecerPedido();
  desligarWifi();
  if (r == HTTP_UPDATE_NO_UPDATES) return 304;   // servidor respondeu "não modificado"
  return erro ? (int16_t)erro : (int16_t)-1;
#endif
}
