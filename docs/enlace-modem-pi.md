# Enlace modem LoRa ↔ Raspberry Pi

O Heltec do gateway é um **modem LoRa transparente**: ele só repassa quadros entre o rádio e o
Raspberry Pi. Este documento descreve as linhas trocadas entre os dois (versão 1 do enlace).

- Firmware do modem: `firmware/no-gateway/src/gateway/main.cpp` e `lib/enlace/`
- Lado do Pi: `gateway/lora-ponte/lora_ponte/quadro.py` e `ponte.py`
- O teste `gateway/lora-ponte/tests/test_contrato_c.py` compila o `quadro.h` do firmware com g++ e
  confere que C++ e Python montam as mesmas linhas.

## Canais físicos

O modem escreve cada linha em **todos** os canais ao mesmo tempo e aceita linhas de qualquer um.
Não é preciso regravar o firmware para trocar de canal: basta o serviço do Pi abrir outra porta.

| Canal | No Heltec | No Pi | Uso |
| --- | --- | --- | --- |
| UART | Serial1, RX = GPIO48, TX = GPIO47 | `/dev/serial0` (GPIO15 RXD / GPIO14 TXD) | Versão final, fios fixos na mesma caixa |
| USB | Serial (UART0 + CP2102) | `/dev/ttyUSB0` ou `/dev/serial/by-id/...` | Bancada |
| Wi-Fi | UDP, porta 1700 (só no ambiente `gateway_wifi`) | `udp:0.0.0.0:1700` | Plano B sem fio e canal redundante |

Todos a 115200 baud, 8N1. A ligação dos fios está em [`gateway-raspberry-pi.md`](gateway-raspberry-pi.md#2-ligação-heltec--pi).

## Formato da linha

```
$TIPO,campo1,campo2,...*CRC\n
```

- Começa com `$` e termina com `*`, 4 dígitos hex maiúsculos e `\n` (`\r\n` também é aceito).
- `CRC` = CRC-16/CCITT-FALSE (polinômio 0x1021, início 0xFFFF, o mesmo do protocolo LoRa) sobre os
  caracteres **entre** `$` e `*`. Exemplo: `"123456789"` → `29B1`.
- Linhas que não começam com `$` são ignoradas. Isso cobre o texto do bootloader do ESP32 no boot,
  as linhas de depuração (`# ...`) e o ruído de um mau contato. Linha com `$` e CRC errado é contada
  como inválida (aparece no `$HB` e no MQTT).
- Tamanho máximo: 600 caracteres (um quadro LoRa de 255 bytes em hex cabe com folga).
- Campos são decimais, exceto `<hex>` (bytes do quadro LoRa em hex maiúsculo) e `<net_id>`.

Por que texto e não binário: dá para ler e até digitar no monitor serial, o CRC por linha detecta
qualquer byte corrompido, e a sincronização volta sozinha no próximo `\n`. A 115200 baud a folga é
enorme (um STATUS vira uma linha de ~55 caracteres, menos de 5 ms).

## Modem → Pi

| Linha | Quando | Campos |
| --- | --- | --- |
| `$BOOT,<versao_enlace>,<fw>,<net_id>,<motivo_reset>` | Ao ligar | Versão do enlace (1), versão do firmware (`modem-1.0`), `NET_ID` em hex, `esp_reset_reason()` (6 = watchdog) |
| `$HB,<uptime_s>,<rx_ok>,<rx_desc>,<tx_ok>,<tx_erro>,<fila_tx>,<linhas_inv>` | A cada 1 s | Contadores desde o boot |
| `$RX,<n>,<rssi>,<snr>,<hex>` | Quadro LoRa recebido e aceito | `n` = contador de recepções do modem (descarta a cópia que chega por outro canal), RSSI em dBm, SNR em dB |
| `$TXOK,<ref>` | Quadro do Pi transmitido | `ref` do `$TX` |
| `$TXERR,<ref>,<motivo>` | Quadro do Pi não transmitido | `cheia` (fila de 8 cheia), `invalido` (hex ruim ou 1º byte ≠ `NET_ID`), `timeout` (rádio não terminou o TX) |

**Filtro do modem antes do `$RX`:** CRC do rádio ok, 1º byte = `NET_ID` (0x42) e os 2 últimos bytes =
CRC-16 dos anteriores (little-endian). Isso vale para qualquer tipo de pacote, inclusive tipos que
ainda não existem. O modem **não** olha versão, tipo, nó, DI, DO ou AI.

## Pi → modem

| Linha | Campos |
| --- | --- |
| `$TX,<ref>,<hex>` | `ref` = 1..65535, escolhido pelo Pi. O quadro entra numa fila de 8 e sai assim que o rádio estiver livre |
| `$HB,<uptime_s>` | A cada 1 s, por todos os canais abertos. O modem mostra na tela por quais canais o Pi está falando |

## Heartbeat e falhas

| Situação | O que acontece |
| --- | --- |
| Cabo solto / USB arrancada | O Pi para de receber `$HB`. Depois de 3,5 s publica `idc/<gw>/gateway/enlace` com `"ok": false` (alarme). Se a porta deu erro (USB arrancada), tenta reabri-la a cada 1..5 s; com um fio da UART solto a porta continua aberta e só o alarme dispara |
| Dois canais (ex.: UART + Wi-Fi) e um cai | O Pi passa a transmitir pelo outro sozinho (`canal_ativo` muda). As recepções continuam pelo canal vivo |
| Pi parado | O modem mostra `Pi: SEM ENLACE!` na tela e continua repassando (o nó repete a mudança de DI até o Pi voltar) |
| Modem travado | O watchdog do loop reinicia a placa em ~5 s; o Pi recebe `$BOOT`. Opcional: o Pi pulsa o RST do Heltec pelo GPIO17 (`MODEM_RESET_CMD`) |
| Bytes corrompidos | CRC da linha errado → descartada e contada em `linhas_invalidas`. Muitas = mau contato ou baud errado |

## Exemplo de sessão

Linhas reais (CRCs corretos). `<` = modem → Pi, `>` = Pi → modem.

```
< $BOOT,1,modem-1.0,42,1*CE7B
< $HB,1,0,0,0,0,0,0*0175
> $HB,1*79AB
< $RX,0,-61,9,4202012B1A00000401005613FFFF055C*299C     STATUS de boot do nó 1A2B (16 bytes)
< $RX,1,-60,8,4202012B1A01000103005613FFFFC145*9110     STATUS de mudança de DI (motivo 1)
> $TX,1,4202032B1A010091B7*F9A2                         ACK do seq 1 para o nó 1A2B
< $TXOK,1*5DED
```

## Testar à mão

No monitor serial do PlatformIO (USB do modem) aparecem as linhas `$HB` a cada segundo. Para mandar
um quadro, gere a linha no PC e cole:

```bash
cd gateway/lora-ponte
python -c "from lora_ponte import protocolo as p, quadro; \
print(quadro.montar('TX', 1, p.montar_comando(0x1A2B, 0, 0b01, 0b01).hex().upper()).decode(), end='')"
```

Isso liga a DO1 do nó `1A2B` (troque pelo id que aparece na tela do nó).
