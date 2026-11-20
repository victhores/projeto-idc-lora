# Protocolo LoRa

Implementação: `firmware/no-gateway/lib/protocolo/protocolo.h`, incluído pelo nó e pelo gateway.
Como os dois compilam o mesmo arquivo, o formato é igual dos dois lados por construção.

Rádio (`lib/protocolo/radio.h`, API `Radio` da Heltec): 916,8 MHz, SF7, 125 kHz, CR 4/5,
preâmbulo 8, 14 dBm, CRC do rádio ligado, tamanho variável. 916,8 MHz em vez de 915,0 porque
um canal de 125 kHz centrado em 915,0 sai um pouco da faixa liberada.

## Cabeçalho (7 bytes, little-endian)

| Campo | Tipo | Descrição |
| --- | --- | --- |
| `netId` | u8 | `NET_ID` (0x42). Pacote de outra rede é descartado |
| `versao` | u8 | `PROTO_VERSAO` (2) |
| `tipo` | u8 | 1 = STATUS, 2 = COMANDO, 3 = ACK, 4 = OTA, 5 = INFO |
| `nodeId` | u16 | Origem no STATUS, destino no COMANDO e no ACK. 16 bits baixos do MAC (`ESP.getEfuseMac() >> 32`) |
| `seq` | u16 | Contador do remetente. No ACK, é o `seq` do STATUS confirmado |

Todo pacote termina com CRC-16/CCITT-FALSE (polinômio 0x1021, início 0xFFFF; "123456789" → 0x29B1)
sobre todos os bytes anteriores.

## Assinatura (no ar, todos os tipos)

No ar, cada pacote leva 4 bytes de assinatura antes do CRC. Sem a chave da rede, ninguém monta um
STATUS que o Pi aceite nem um COMANDO, ACK ou OTA que o nó aceite.

```
pacote da tabela abaixo, sem o CRC | assinatura (4) | CRC-16 de tudo antes
assinatura = HMAC-SHA256(chave, pacote sem o CRC)[0..3]
```

- **Chave:** 16 bytes, iguais nos nós (`include/chave_lora.h`, fora do git, modelo em
  `include/chave_lora_exemplo.h`) e no Pi (`LORA_CHAVE` no `/etc/lora-ponte.env`). Sem eles, os dois
  lados usam a mesma chave de demonstração, que está no GitHub e só serve para teste.
- **Tamanho no ar** = tamanho da tabela + 4 (STATUS 20, COMANDO 15, ACK 13, OTA 18, INFO 19).
- **O modem não muda:** ele continua conferindo só o `netId` e o CRC dos 2 últimos bytes.
- **Quem confere:** o nó, em `lib/protocolo/assinatura.h` (`quadroAbrirAssinado`), e o Pi, em
  `lora_ponte/assinatura.py`. Quadro recusado não recebe ACK, não vai para o MQTT e soma em
  `rx_sem_assinatura` no tópico `gateway/enlace`. No nó, aparece no monitor serial.
- **Limites (prova de conceito):** uma chave para a rede toda, e nenhuma proteção contra repetição
  (um quadro gravado no ar e retransmitido depois continua valendo). Para fechar isso: chave por nó
  e um contador dentro da parte assinada.

## Mensagens

Tamanhos sem a assinatura (é o que as structs de `protocolo.h` têm):

| Tipo | Direção | Tamanho | Corpo |
| --- | --- | --- | --- |
| STATUS | nó → gw | 16 | motivo (1) · DI bits (1) · DO bits reais (1) · AI mV u16 × 2 · CRC |
| COMANDO | gw → nó | 11 | máscara (1) · valor (1) · CRC |
| ACK | gw → nó | 9 | só o cabeçalho + CRC |
| OTA | gw → nó | 14 | ação (1) · versão (3) · flags (1) · CRC |
| INFO | nó → gw | 15 | evento (1) · versão rodando (3) · erro i16 · CRC |

OTA e INFO são da atualização remota do firmware: detalhes em [`ota-firmware.md`](ota-firmware.md).
O INFO tem `seq` próprio e não entra na contagem de perdidos dos STATUS.

- **Motivo do STATUS:** 0 = periódico, 1 = mudança de DI, 2 = mudança de AI, 3 = resposta a comando, 4 = boot.
- **DI:** bit 0 = DI1. 1 = entrada ligada (24 V no borne).
- **AI:** mV do campo (0..10 000), já com o divisor da PCB. `0xFFFF` = sem leitura (ADS1115 não responde); o gateway publica `null`.
- **COMANDO:** só as saídas com bit 1 na máscara mudam, para o valor do mesmo bit em `valor`.

## Quando o nó transmite

| Situação | Motivo | Confirmação |
| --- | --- | --- |
| Ligou | boot | Não |
| DI mudou (debounce 30 ms) | mudança de DI | **Sim:** repete até receber ACK, esperando 1 s, 2 s, 4 s, 8 s, 10 s... (+ até 25 % aleatório). Cada repetição leva o estado atual e um `seq` novo. Vale o ACK de qualquer `seq` desde a mudança |
| Alguma AI variou ≥ 200 mV (2 % do fundo de escala) | mudança de AI | Não |
| 10 s ±1 s sem transmitir | periódico | Não |
| Recebeu COMANDO | resposta a comando | O próprio STATUS confirma o comando |
| Logo depois do BOOT e a cada 1 min | INFO (versão do firmware) | Não |

Nunca transmite com menos de 300 ms de intervalo.

## Comandos (serviço `lora-ponte` no Pi)

- No máximo 1 comando pendente por nó (um comando novo para o mesmo nó é mesclado ao pendente).
- Até 3 tentativas, com 1,5 s + até 0,5 s aleatório entre elas.
- O comando é dado como cumprido quando qualquer STATUS do nó mostra as DO pedidas (`cmd/ack` com
  `ok`); senão, `falhou`.

## Duplicados, perdidos, offline e ACK (serviço `lora-ponte` no Pi)

- `seq` repetido = duplicado (não é publicado, mas o ACK é enviado de novo).
- Salto de `seq` < 1000 conta como pacotes perdidos; um BOOT zera a contagem.
- Nó fica offline depois de 3 × 11 s ≈ 33 s sem nenhum pacote (RF09).
- O ACK da mudança de DI é montado no Pi e volta pelo modem em dezenas de milissegundos, bem antes da
  1ª repetição do nó (1 s).

Implementação: `gateway/lora-ponte/lora_ponte/rede.py` (testes em `tests/test_rede.py`).

## Do rádio ao Pi

O Heltec do gateway é só um modem: ele confere o `netId` e o CRC (1º byte e 2 últimos, iguais para
todos os tipos) e repassa o quadro inteiro ao Pi em hex, com RSSI e SNR. Formato das linhas:
[`enlace-modem-pi.md`](enlace-modem-pi.md). Tópicos MQTT publicados pelo Pi: [`topicos-mqtt.md`](topicos-mqtt.md).

Se o protocolo mudar (`protocolo.h`), atualize também `gateway/lora-ponte/lora_ponte/protocolo.py`.
O teste `tests/test_contrato_c.py` compila o `.h` (e o `assinatura.h`) e acusa qualquer diferença.
O modem só precisa ser regravado se mudar o `NET_ID`.
