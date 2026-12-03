#pragma once
// ============================================================================
//  Enlace entre o modem LoRa (Heltec do gateway) e o Raspberry Pi.
//
//  O mesmo quadro (ver quadro.h) sai por TODOS os canais ao mesmo tempo, e entra por qualquer um:
//    - USB  : Serial (UART0 + CP2102 da placa). Prático na bancada.
//    - UART : Serial1 nos pinos ENLACE_UART_RX/TX, ligados direto ao GPIO14/15 do Pi.
//             É o canal da versão final (fios fixos dentro da caixa, sem conector USB).
//    - WIFI : UDP para o Pi (só se compilar com -DENLACE_WIFI). Plano B sem fio, e também
//             canal redundante: se o cabo falhar, o serviço do Pi continua recebendo pelo Wi-Fi.
//
//  Como o modem fala por todos os canais, não é preciso regravar o firmware para trocar a USB
//  pelos fios: basta o serviço do Pi abrir a porta certa.
// ============================================================================
#include <Arduino.h>
#include "quadro.h"

#define ENLACE_VERSAO 1          // versão do formato das linhas (docs/enlace-modem-pi.md)

// Pinos da UART para o Pi (marcados 47 e 48 na serigrafia da V3). No gateway estão livres
// (no nó, placa-base rev A, eles são DO1/DO2, mas o gateway não usa a PCB do nó).
#ifndef ENLACE_UART_RX
#define ENLACE_UART_RX 48        // recebe do GPIO14 (TXD) do Pi
#endif
#ifndef ENLACE_UART_TX
#define ENLACE_UART_TX 47        // envia para o GPIO15 (RXD) do Pi
#endif
#ifndef ENLACE_BAUD
#define ENLACE_BAUD 115200
#endif

enum CanalEnlace : uint8_t { CANAL_USB = 0, CANAL_UART = 1, CANAL_WIFI = 2, N_CANAIS = 3 };

// Um quadro válido recebido do Pi, já separado em campos (campos[0] = tipo).
struct LinhaRecebida {
  CanalEnlace canal;
  char   *campos[QUADRO_MAX_CAMPOS];
  uint8_t n;
};
typedef void (*CallbackLinha)(const LinhaRecebida &l);

void enlaceInit(CallbackLinha aoReceber);
void enlaceProcessar();                         // chamar SEMPRE no loop(): lê os canais
void enlaceEnviar(const char *fmt, ...);        // corpo no estilo printf, sem '$' nem CRC

bool        enlaceCanalExiste(CanalEnlace c);   // false para WIFI sem -DENLACE_WIFI
const char *enlaceNomeCanal(CanalEnlace c);
uint32_t    enlaceUltimoPiMs(CanalEnlace c);    // millis() do último quadro válido do Pi (0 = nunca)
uint32_t    enlaceLinhasInvalidas();            // linhas com '$' mas CRC errado (mau contato?)
bool        enlaceWifiConectado();
