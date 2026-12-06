# Memória de cálculo (placa-base do nó, rev A)

Cada cálculo traz a fórmula, os valores escolhidos e o componente comercial adotado.
Referências de componente seguem o esquemático `hardware/pcb-node/no-idc.kicad_sch`.

## 1. Entrada digital 24 V (D1x, R1x, D2x, U1x)

Caminho da corrente: borne DIx → zener 8,2 V → R 2k2 → LED amarelo → LED do PC817 → COM.

Quedas: Vz = 8,2 V, LED amarelo ≈ 2,0 V, LED do PC817 ≈ 1,2 V. Soma = 11,4 V.

    I = (Vin − 11,4 V) / 2,2 kΩ

| Vin | I no LED do opto | Estado |
| --- | --- | --- |
| 5 V | 0 | desligado (abaixo do zener) |
| 11 V | 0 | desligado |
| 15 V | 1,6 mA | ligado |
| 24 V | 5,7 mA | ligado (nominal) |
| 30 V | 8,5 mA | ligado (PC817 aguenta 50 mA) |

Potência no resistor a 24 V: 12,6² / 2200 = 72 mW. Resistor de 1/4 W tem folga de 3×.
Potência no zener: 8,2 V × 5,7 mA = 47 mW (1N4738A é de 1 W).

Lado lógico (rev A): pull-up interno do ESP32 (`INPUT_PULLUP`, ~45 kΩ típico; os pull-ups externos de
10 kΩ R21–R24 ficaram fora da placa). Puxar o GPIO para 0 pede 3,3 / 45k ≈ 0,07 mA; com CTR mínimo de
50 % do PC817, bastam ~0,15 mA no LED, o que acontece logo acima do limiar do zener (~11,7 V). Com o
pull-up externo de 10 kΩ seriam 0,66 mA no LED, a partir de ~13 V. Nos dois casos a entrada fica desligada
abaixo de 11 V e liga com certeza a 15 V (norma IEC 61131-2 tipo 1).

Filtro: ~45 kΩ × 10 nF ≈ 0,45 ms (0,1 ms com 10 kΩ). Tira ruído rápido sem atrasar a leitura (V07 pede ≤ 2 s);
o firmware ainda faz debounce de 30 ms.

## 2. Saída a relé (Q1/Q2, K1/K2)

Bobina do SRD-05VDC-SL-C: 5 V, 70 Ω → I = 5 / 70 ≈ 71 mA.

Base do BC337 com 1 kΩ: Ib = (3,3 − 0,7) / 1000 = 2,6 mA. Com ganho mínimo de 100, o
transistor conduz até 260 mA, quase 4× a bobina, então satura com folga.

Pull-down de 10 kΩ na base: mantém o relé desligado enquanto o GPIO ainda está flutuando no boot.

LED da saída: (5 − 2,0) / 2,2 kΩ ≈ 1,4 mA (indicação, não precisa de mais).

## 3. Entrada analógica 0–10 V (R41..R44, ADS1115)

Divisor: 22 kΩ em cima, 10 kΩ embaixo.

    Vadc = Vin × 10 / (22 + 10) = Vin / 3,2
    10 V → 3,125 V   (ganho do ADS1115 em ±4,096 V, sobra de 31 %)

Resolução: 4,096 V / 32768 = 125 µV no ADC, ou 0,4 mV na entrada de 0–10 V.

Carga do ADS1115 sobre o divisor: impedância de entrada ≥ 6 MΩ, contra 6,9 kΩ do divisor →
erro de ~0,1 %, que a calibração remove.

Tolerância: resistores de 1 % dão até ~1,4 % de erro de ganho. A meta do V04 (≤ 1 %) pede
calibração de 2 pontos (0 V e 10 V). **Ainda não implementada:** o firmware usa o fator teórico
fixo `AI_FATOR = 3,2` (`firmware/no-gateway/lib/protocolo/pinos.h`).

Proteção: com 24 V ligados por engano, (24 − 3,3 − 0,7) / 22 kΩ ≈ 0,9 mA vão pelo 1N4148
para o 3V3. O ADS1115 suporta até 10 mA nas entradas.

Filtro: 6,9 kΩ (Thévenin do divisor) × 100 nF → corte em 230 Hz.

## 4. Monitor do 24 V (R2, R3)

    Vadc = V24 × 10 / (100 + 10) = V24 / 11
    24 V → 2,18 V;  30 V → 2,73 V

Previsto para o diagnóstico (RF17); o firmware ainda não lê este canal (A2).

## 5. Fonte e consumo

| Carga em 5 V | Corrente |
| --- | --- |
| Heltec (LoRa TX + OLED) | 150 mA |
| Pico de Wi-Fi (OTA) | 400 mA |
| 2 relés | 142 mA |
| LEDs, ADS1115, pull-ups | 20 mA |
| **Pior caso** | **~600 mA** |

Regulador chaveado de 1 A (K7805-1000R3), eficiência ~90 %:
I24 = 5 V × 0,6 A / (24 V × 0,9) ≈ 140 mA.

Por que não um 7805 linear: (24 − 5) V × 0,6 A = 11,4 W de calor.

PTC de 0,75 A: segura o pior caso (140 mA) mais os relés chaveando cargas leves, e desarma
num curto de borne.

Queda no 1N5819 até o Heltec: ~0,3 V → o Heltec recebe 4,7 V, dentro da faixa do pino 5V
(4,7–6 V), e o LDO de 3,3 V dele precisa de ~3,6 V.

## 6. Saída analógica 0–10 V (fase 2: U20, R50, R51)

    Ganho = 1 + 20k / 10k = 3   →   3,3 V × 3 = 9,9 V

LM358 em 24 V consegue chegar a ~22 V na saída, então 10 V fica dentro da faixa.
