#pragma once
// Chave da assinatura dos quadros LoRa (lib/protocolo/assinatura.h).
// Copie este arquivo para include/chave_lora.h (que fica fora do git) e troque os 16 bytes.
// Têm que ser os MESMOS do LORA_CHAVE do lora-ponte (/etc/lora-ponte.env), em hex.
//
// Para gerar uma chave e já ter as duas formas:
//   python3 -c "import secrets; k=secrets.token_bytes(16); print('LORA_CHAVE=' + k.hex()); print('#define CHAVE_LORA { ' + ', '.join(f'0x{b:02x}' for b in k) + ' }')"
//
// Exemplo (NÃO use esta):
//   LORA_CHAVE=00112233445566778899aabbccddeeff
#define CHAVE_LORA { 0x00, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, \
                     0x88, 0x99, 0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0xff }
