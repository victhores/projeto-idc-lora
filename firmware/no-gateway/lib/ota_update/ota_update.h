#pragma once
// Atualização remota do firmware (OTA): baixa o .bin por HTTP no Wi-Fi e instala.
// Usada pelo nó (o pedido chega por LoRa) e pelo modem do gateway (o pedido chega do Pi pelo
// enlace serial).
//
// Esta biblioteca não sabe nada de LoRa nem do enlace: quem decide QUANDO atualizar e avisa o
// Pi é o main.cpp de cada firmware. Aqui ficam só as três peças que dependem do ESP32:
//   1. baixar e gravar a versão nova na outra partição de app (HTTPUpdate do core Arduino);
//   2. lembrar, entre um boot e outro, qual versão foi pedida (NVS, via Preferences);
//   3. o "teste no 1º boot" com rollback: a versão nova começa como PENDENTE e só vira
//      definitiva quando o main.cpp chama otaConfirmar(). Se ela travar, reiniciar antes
//      disso ou chamar otaDesfazer(), o bootloader volta para a versão anterior.
//
// Rede e servidor: include/wifi_segredos.h (copie de wifi_segredos_exemplo.h). O arquivo
// baixado é  OTA_URL_BASE "/<OTA_NOME>-<maior>.<menor>.<correção>.bin", com OTA_NOME = "node"
// (padrão) ou "gateway" (-DOTA_NOME no platformio.ini). Guia: docs/ota-firmware.md

#include <Arduino.h>
#include <stdint.h>

struct VersaoFw {
  uint8_t maior, menor, correcao;
};

inline bool operator==(const VersaoFw &a, const VersaoFw &b) {
  return a.maior == b.maior && a.menor == b.menor && a.correcao == b.correcao;
}
inline bool operator!=(const VersaoFw &a, const VersaoFw &b) { return !(a == b); }

// Como o firmware atual subiu, decidido por otaInit().
enum EstadoBoot : uint8_t {
  BOOT_NORMAL,         // nenhuma atualização em andamento
  BOOT_NOVO_PENDENTE,  // 1º boot da versão nova: teste em andamento, chame otaConfirmar()
  BOOT_NOVO_OK,        // versão nova, mas o bootloader não tem rollback: já vale direto
  BOOT_ROLLBACK,       // tinha pedido outra versão e voltou para esta (a nova falhou)
};

typedef void (*CallbackProgresso)(uint8_t porcento);

// Versão deste firmware, vinda de -DFW_VERSAO="x.y.z" no platformio.ini.
VersaoFw otaVersaoAtual();
// "1.2.3" -> {1,2,3}. false se o texto não tiver esse formato.
bool otaLerVersao(const char *texto, VersaoFw &v);
// {1,2,3} -> "1.2.3" (buf com pelo menos 12 bytes).
const char *otaTextoVersao(const VersaoFw &v, char *buf);

// Chamar uma vez no setup(), antes de qualquer outra função daqui.
EstadoBoot otaInit();
EstadoBoot otaEstadoBoot();
// Versão que tinha sido pedida (válido em BOOT_ROLLBACK, BOOT_NOVO_*).
VersaoFw otaVersaoPedida();

// true enquanto a versão atual está em teste (BOOT_NOVO_PENDENTE e ainda sem confirmar).
bool otaAguardandoConfirmacao();
// A versão nova funcionou: cancela o rollback e esquece o pedido.
void otaConfirmar();
// A versão nova não funcionou: marca como inválida e reinicia na anterior. Não retorna.
void otaDesfazer();
// Esquece o pedido gravado na NVS (depois de avisar o gateway sobre um BOOT_ROLLBACK etc.).
void otaEsquecerPedido();

// Liga o Wi-Fi, baixa a versão 'alvo' do servidor e grava na outra partição.
// BLOQUEANTE (de alguns segundos a ~1 min). Desligue o watchdog do loop antes.
// Se der certo, reinicia a placa e NÃO retorna. Se falhar, desliga o Wi-Fi e retorna o
// código de erro (ErroOta em protocolo.h, ou o código da HTTPUpdate).
int16_t otaBaixarEInstalar(const VersaoFw &alvo, CallbackProgresso progresso = nullptr);

// true se o firmware foi compilado com wifi_segredos.h (sem ele a OTA sempre falha).
bool otaConfigurada();
