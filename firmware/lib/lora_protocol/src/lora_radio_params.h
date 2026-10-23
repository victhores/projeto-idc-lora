// Parametros de radio comuns ao no e ao radio do gateway. Precisam ser iguais nos dois lados.
#pragma once

#define LORA_FREQ_MHZ 915.0  // faixa ISM 902-907,5 / 915-928 MHz (Anatel)
#define LORA_BW_KHZ 125.0
#define LORA_SF 7
#define LORA_CR 5
#define LORA_SYNC_WORD 0x12  // privado (nao LoRaWAN)
#define LORA_TX_DBM 14
#define LORA_PREAMBLE 8
#define LORA_TCXO_V 1.8  // Heltec V3: conferir; se o radio nao iniciar, testar 1.6

#define NET_ID 0x42  // trocar se outro grupo usar o mesmo net_id no laboratorio
