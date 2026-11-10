#pragma once
// Leitura das entradas analógicas pelo ADS1115, sem bloquear o loop().
// Valores em mV do campo (0..10 000, já com o divisor da PCB); AI_ERRO (0xFFFF) quando o ADS não responde.

#include <Arduino.h>
#include <protocolo.h>

void analogicasInit();                               // sobe o Wire1 e procura o ADS
void analogicasProcessar();                          // chamar SEMPRE no loop(); nunca espera
void analogicasLer(uint16_t ai_mv[N_AI]);            // copia os últimos valores médios
bool analogicasOk();                                 // ADS conectado e respondendo
bool analogicasEsperarPrimeiraLeitura(uint32_t timeoutMs);  // só para o setup()
