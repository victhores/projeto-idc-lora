#pragma once
// ============================================================================
//  OTA do nó: baixa a imagem nova por Wi-Fi do servidor do Pi (lora-ponte), conferindo
//  tamanho e SHA-256, e cuida da confirmação/retorno da imagem depois do boot.
//
//  Quem decide QUANDO atualizar é o gateway, pelo LoRa (MSG_OTA, ver protocolo.h).
//  O Wi-Fi só fica ligado durante o download; no resto do tempo o nó é só LoRa.
//
//  Proteção contra imagem ruim (não depende do bootloader):
//    - antes de reiniciar, grava na NVS qual era a partição anterior;
//    - cada boot da imagem nova sem confirmação soma 1; no OTA_MAX_BOOTS_PENDENTE-ésimo
//      (travou/reiniciou pelo watchdog) volta para a anterior;
//    - se em OTA_CONFIRMAR_MS o gateway não confirmar o INFO_OTA_NOVA, também volta.
// ============================================================================
#include <Arduino.h>
#include <protocolo.h>

// Chamar logo no início do setup(), antes de qualquer coisa que possa travar.
// Pode não retornar (se for hora de voltar para a imagem anterior, reinicia).
void otaInicioBoot();

// Que evento o nó deve anunciar no MSG_INFO deste boot (INFO_BOOT, INFO_OTA_NOVA ou
// INFO_OTA_VOLTOU) e a qual OTA ele se refere (4 primeiros bytes do SHA-256).
EventoInfo otaEventoDoBoot(uint8_t sha4[4]);

bool otaPendente();          // rodando uma imagem nova ainda não confirmada
void otaConfirmar();         // gateway confirmou o INFO_OTA_NOVA: a imagem fica
bool otaTempoEsgotado();     // pendente há mais de OTA_CONFIRMAR_MS
void otaVoltar();            // volta para a imagem anterior e reinicia

// true se 'sha' é a imagem pendente que está rodando agora (ordem repetida do gateway).
bool otaEhImagemPendente(const uint8_t sha[32]);

// Liga o Wi-Fi, baixa e grava a imagem. Bloqueia (dezenas de segundos), mas alimenta o
// watchdog. Em OTA_OK a imagem nova já é a de boot: o chamador só precisa reiniciar.
typedef void (*CallbackProgresso)(uint8_t porcento);
ErroOta otaBaixar(const PacoteOta &pedido, CallbackProgresso progresso);

const char *otaNomeErro(uint8_t erro);
