# Placa-base do nó (rev A)

Placa onde o Heltec WiFi LoRa 32 V3 encaixa. Ela recebe 24 V do painel e entrega ao nó
4 entradas digitais isoladas, 2 saídas a relé e 2 entradas analógicas 0–10 V. Também deixa
footprints prontos para a fase 2 (saída 0–10 V e RS-485/Modbus).

| Arquivo | O que é |
| --- | --- |
| `no-idc.kicad_pro` / `no-idc.kicad_sch` | Projeto KiCad. Abre no KiCad 8 (o arquivo está no formato do KiCad 7, que o 8 converte ao salvar) |
| `no-idc.pdf` | Esquemático em PDF, para revisar sem abrir o KiCad |
| `bom.csv` | Lista de materiais agrupada, gerada junto com o esquemático |
| `tools/gerar_esquematico.py` | Script que gerou o esquemático a partir da lista de ligações. Depois da revisão, o `.kicad_sch` vira a fonte e o script só serve para recomeçar |
| `../calculos/README.md` | Memória de cálculo de cada bloco |

O esquemático está no estilo "por rótulos": cada componente tem os pinos ligados a rótulos com
o nome da rede (ex.: `DI1_LOG`), e componentes com o mesmo rótulo estão ligados. A
conectividade foi conferida exportando o netlist com o `kicad-cli` e comparando pino a pino
com a lista de ligações (0 divergências). Antes do layout, rode o ERC no KiCad 8.

## Diagrama de blocos

```mermaid
flowchart LR
    subgraph CAMPO["Lado de campo (24 V do painel)"]
        V24["Borne 24 V"]
        DIIN["Bornes DI1..DI4 + COM"]
        AIIN["Bornes AI1, AI2, 0V"]
        DOOUT["Bornes DO1, DO2<br/>COM / NA / NF"]
    end

    subgraph PWR["1. Alimentação"]
        PROT["PTC 0,75 A<br/>1N5822 (inversão)<br/>TVS P6KE33CA"]
        BUCK["Regulador chaveado<br/>24 V → 5 V 1 A (SIP-3)"]
        DIO["1N5819<br/>(não volta para a USB)"]
    end

    subgraph NODE["2. Heltec WiFi LoRa 32 V3"]
        ESP["ESP32-S3 + SX1262<br/>LDO 3,3 V interno"]
    end

    subgraph DI["3. Entradas digitais x4"]
        OPTO["Zener 8V2 + 2k2 + LED<br/>PC817"]
    end

    subgraph DO["4. Saídas x2"]
        RELE["BC337 + relé 5 V<br/>jumper 24V / COM / 0V"]
    end

    subgraph AI["5. Entradas analógicas x2"]
        DIV["Divisor 22k/10k<br/>grampo 1N4148"]
        ADS["Módulo ADS1115<br/>16 bits, I2C 0x48"]
    end

    subgraph OPT["6. Fase 2 (não montar)"]
        DAC["MCP4725 + LM358<br/>saída 0-10 V"]
        RS485["MAX3485<br/>RS-485 / Modbus"]
    end

    V24 --> PROT --> BUCK --> DIO --> ESP
    PROT -- "+24V" --> RELE
    PROT -- "+24V (monitor)" --> ADS
    BUCK -- "+5V" --> RELE
    DIIN --> OPTO -- "GPIO 47, 48, 33, 34" --> ESP
    ESP -- "GPIO 4, 5" --> RELE --> DOOUT
    AIIN --> DIV --> ADS -- "I2C GPIO 41/42" --> ESP
    ESP -. "I2C" .-> DAC
    ESP -. "UART GPIO 19/20/40" .-> RS485
```

## Escolhas por bloco

### 1. Alimentação 24 V → 5 V
- **Proteção:** PTC rearmável de 0,75 A (curto em borne não queima nada), diodo Schottky 1N5822
  em série (ligou invertido, nada acontece) e TVS P6KE33CA (surtos de painel).
- **Regulador:** módulo chaveado SIP-3 pino a pino com o 7805 (K7805-1000R3 da Mornsun, ou
  TRACO TSR 1-2450 se achar mais fácil). Aceita até 36 V e entrega 1 A. Um 7805 linear
  dissiparia uns 12 W com 24 V na entrada, então não serve.
- **Diodo 1N5819 até o pino 5V do Heltec:** a Heltec recomenda só uma fonte ligada por vez. O
  diodo impede que os 5 V da placa voltem para a USB do PC quando os dois estiverem ligados
  durante a gravação. O Heltec recebe cerca de 4,7 V, o que sobra para o LDO de 3,3 V dele.
- **Monitor do 24 V:** divisor 100k/10k no canal A2 do ADS1115, que alimenta o diagnóstico RF17.
- **Borne "24V AUX":** 24 V já protegido, para alimentar sensores ou o COM dos relés.

### 2. Heltec V3, I2C e expansão
- O Heltec encaixa em duas barras fêmeas 1x18. Assim ele sai da placa para gravar ou trocar.
- **Antes do layout:** medir com paquímetro a distância entre as duas fileiras de pinos e a
  posição da antena. O manual da Heltec não traz essa medida. Deixar a antena para fora da
  borda da placa e sem cobre embaixo dela.
- Barra de expansão J12 de 8 pinos, na mesma ordem da barra J3 do Heltec para a trilha não cruzar na
  placa face simples: GND, 3V3, IO46, IO45, SCL, SDA, IO39, IO3.

### 3. Entradas digitais 24 V isoladas (x4)
- Zener 8,2 V + resistor 2k2 + LED amarelo + LED do PC817, para cada canal.
- **Por que o zener:** sem ele, 5 V de ruído já acenderiam o optoacoplador. Com ele, a entrada
  fica desligada abaixo de ~11 V e liga com certeza a partir de 15 V, como pede a norma de CLP
  (IEC 61131-2 tipo 1: ligado acima de 15 V, desligado abaixo de 5 V).
- **1N4148 em antiparalelo:** se alguém ligar a entrada invertida, a corrente passa por ele e o
  LED do opto não queima.
- **LED amarelo em série:** mostra o estado da entrada sem precisar de PC (ajuda na banca, V02).
- **Lado do ESP32:** pull-up interno do ESP32 (`INPUT_PULLUP`, já usado no firmware) e 10 nF de filtro. Os
  pull-ups externos R21–R24 continuam no esquemático, mas fora da placa na rev A. Lógica invertida: entrada em
  24 V → GPIO em 0. O firmware lê "ativo" como nível baixo (`lerEntradasDigitais()` no `src/node/main.cpp`).
- **Isolação:** o lado de campo (DIx, COM) não tem ligação elétrica com o GND da placa. O teste
  V02 de continuidade passa.

### 4. Saídas digitais a relé (x2)
- BC337 aciona um relé SRD-05VDC-SL-C (bobina de 5 V), com 1N4148 de roda livre e LED vermelho
  que acende junto com a bobina.
- 1k na base e 10k de pull-down. O relé não pulsa durante o boot do ESP32.
- **Jumper de modo por saída (JP2/JP3, 3 pinos):**
  - 24V–COM: a saída manda +24 V quando liga (entrada de CLP tipo PNP / sink).
  - COM–0V: a saída manda 0 V quando liga (entrada de CLP tipo NPN / source).
  - Sem jumper: contato seco, livre para qualquer carga.
  Usamos jumper e não DIP switch porque no DIP as duas chaves podem ficar ligadas juntas e
  curto-circuitar o 24 V com o 0 V. Com o jumper isso não acontece.
- O PTC de 0,75 A limita a corrente total. Para entrada de CLP (poucos mA) sobra muito.

### 5. Entradas analógicas 0–10 V (x2)
- Divisor 22k/10k (1 %): 10 V viram 3,125 V. O ADS1115 lê com ganho ±4,096 V e 16 bits.
- 100 nF no divisor (filtro em ~230 Hz) e 1N4148 grampeando em 3V3 e GND. Se alguém ligar
  24 V na entrada analógica, o resistor de 22k limita a corrente a ~1 mA e nada queima.
- **ADS1115 em módulo** (placa azul vendida no Brasil) encaixado numa barra fêmea, mais fácil
  do que soldar o chip MSOP-10 à mão.
- A meta de erro ≤ 1 % (V04) se cumpre com calibração de 2 pontos no firmware (0 V e 10 V),
  que corrige a tolerância dos resistores.

### 6. Fase 2 (fora da placa na rev A)

Na rev A caseira (face simples) estes blocos ficaram **fora da PCB**: os símbolos continuam no
esquemático, mas com "não colocar na placa". Para voltar com eles, mude `FASE2_NA_PLACA = True` em
`tools/gerar_esquematico.py`.

- **Saída 0–10 V:** módulo MCP4725 + LM358 alimentado em 24 V com ganho 3 (3,3 V → 9,9 V).
- **RS-485:** MAX3485 (3,3 V), terminação de 120 Ω por jumper, para Modbus RTU.
- Custam pouco espaço e evitam refazer a placa se der tempo.

## Mapa de pinos do Heltec V3

Pinos conferidos no manual oficial (HTIT-WB32LA_V3 Rev 1.1). A Heltec recomenda para uso externo
os GPIOs 1, 2, 4–7, 19, 20, 47 e 48. Evitamos 35–38, 26, 21 (reset do OLED), 0 (botão),
35/36 (LED e Vext), 37/1 (leitura de bateria) e 43/44 (USB-serial).

| Função | GPIO | Barra/pino do Heltec | Obs. |
| --- | --- | --- | --- |
| DI1..DI4 | 47, 48, 33, 34 | J2-13, J2-14, J2-12, J2-11 | Lógica invertida. Mesmos pinos do firmware validado na bancada (10/11/2026). 33/34 estão livres no ESP32-S3FN8 do V3 (sem PSRAM) |
| DO1, DO2 | 4, 5 | J3-15, J3-16 | Antes eram 45/46 (strapping) e depois 47/48. GPIO 6 e 7 ficam livres |
| I2C SDA / SCL | 41 / 42 | J3-8 / J3-7 | I2C padrão da placa no Arduino |
| ALERT do ADS1115 | 2 | J3-13 | Opcional |
| RS-485 TX / RX / DE | 19 / 20 / 40 | J2-18 / J2-17 / J3-9 | Fase 2 |
| Expansão | 3, 39, 45, 46 | J3-14, J3-10, J3-6, J3-5 | 3, 45 e 46 são de strapping: não forçar nível no boot |
| 5 V (entrada) | — | J2-2 | Via 1N5819 |
| 3V3 (saída do LDO do Heltec) | — | J3-2, J3-3 | Alimenta ADS1115, pull-ups e MAX3485 |
| GND | — | J2-1, J3-1 | |

Os pinos do firmware ficam em `firmware/no-gateway/lib/protocolo/pinos.h`.

## Consumo estimado (5 V)

| Carga | Corrente |
| --- | --- |
| Heltec em operação (LoRa TX, OLED) | ~150 mA |
| Pico de Wi-Fi na atualização OTA | ~400 mA |
| 2 relés ligados | 2 × 75 mA |
| LEDs, ADS1115, pull-ups | ~20 mA |
| **Pior caso** | **~600 mA** (regulador de 1 A) |

No lado de 24 V isso dá cerca de 150 mA, além do que os relés chavearem para fora.

## Lista de materiais (resumo, 1 placa)

Preços aproximados de lojas brasileiras e AliExpress em out/2026. Servem só para dimensionar,
confira na compra.

| Item | Qtd | Onde achar | ~R$ |
| --- | --- | --- | --- |
| Regulador K7805-1000R3 (ou TSR 1-2450) | 1 | AliExpress, LCSC, Mouser | 10–45 |
| Relé SRD-05VDC-SL-C | 2 | Qualquer loja de eletrônica | 8 |
| Módulo ADS1115 | 1 | Eletrogate, Baú da Eletrônica, Mercado Livre | 30 |
| PC817 | 4 | Qualquer loja | 3 |
| Bornes KF301 5,08 mm (2 e 3 vias) | 8 | Qualquer loja ("borne KRE") | 12 |
| Barra de pinos fêmea 1x40 (46 pinos por placa) | 2 | Qualquer loja | 8 |
| Barra de pinos macho 1x40 + 2 jumpers (shunts) | 1 | Qualquer loja | 4 |
| Diodos (1N5822, 1N5819, 1N4738A, 1N4148, P6KE33CA) | 17 | Qualquer loja | 10 |
| BC337, LEDs, PTC, resistores, capacitores | ~45 | Qualquer loja | 20 |
| **Componentes por placa** | | | **~100–130** |
| PCB caseira: placa cobreada face simples 10×15 cm, percloreto | — | Qualquer loja | ~30 |

Lista completa por referência em [`bom.csv`](bom.csv).

## Layout da PCB (rev A, caseira, face simples)

`no-idc.kicad_pcb` é a placa de **125 × 95 mm** (cabe numa placa cobreada de 10 × 15 cm), **roteada**:
componentes na face de cima, trilhas na face de baixo (B.Cu) e **9 jumpers de fio** por cima (as trilhas
em F.Cu). O DRC fica limpo com isolação de 0,4 mm: nenhuma violação e nenhuma ligação faltando, só avisos
de serigrafia (que não existe na placa caseira).

| Região | O que tem |
| --- | --- |
| Alto, à esquerda | Heltec com o USB na borda esquerda (para gravar com a placa montada) e o IPEX da antena voltado para o centro. Embaixo do Heltec só componentes baixos (R4, R5, C6) |
| Embaixo do Heltec | Barra de expansão J12 e soquete do ADS1115 (J13). Divisores e grampos das AIs e o monitor do 24 V ficam embaixo do módulo |
| Canto inferior esquerdo | Alimentação: borne 24 V (J1), 24 V AUX (J2), PTC, 1N5822, TVS, regulador, LED verde |
| Baixo, no centro | Borne das AIs (J8) |
| Alto, à direita | 4 entradas digitais em linhas (lógica à esquerda do PC817, campo à direita) e os bornes J5/J4 na borda direita. O GND da lógica chega por uma trilha vertical entre os pinos 3/4 dos PC817 e a barreira |
| Baixo, à direita | 2 relés com BC337, LEDs e jumpers de modo; bornes J6/J7 na borda direita |

Trilhas: 0,8 mm nos sinais e GND, 1,0 mm em 24 V, VIN, 5 V e nos contatos dos relés (a corrente máxima é
~0,75 A pelo PTC). A região de campo das DIs (x ≥ 84 mm, y ≤ 42 mm) só tem redes de campo.

Mudanças no esquemático para a placa caseira: BC337 com footprint `TO-92_Inline_Wide` (passo 2,54 mm),
J12 na ordem da barra J3, fase 2 fora da placa e pull-ups R21–R24 fora da placa (o firmware usa o
pull-up interno).

### Jumpers (fios por cima da placa)

| # | Rede | De (x, y mm) | Até (x, y mm) | Comprimento |
| --- | --- | --- | --- | --- |
| 1 | +24V | 47,4; 52,4 | 55,7; 52,4 | 8 mm |
| 2 | +24V | 90,2; 65,7 | 94,7; 65,7 | 5 mm |
| 3 | +24V | 21,2; 58,4 | 23,9; 61,2 | 4 mm |
| 4 | +5V | 30,7; 71,9 | 34,7; 71,9 | 4 mm |
| 5 | +5V | 73,7; 60,2 | 74,2; 64,2 | 4 mm |
| 6 | +3V3 | 16,4; 43,9 | 30,4; 55,7 | 20 mm |
| 7 | I2C_SDA | 26,2; 37,4 | 34,2; 40,9 | 9 mm |
| 8 | EXP_IO3 | 30,4; 38,9 | 37,9; 35,9 | 9 mm |
| 9 | DO2_CTL | 61,7; 53,2 | 72,9; 72,9 | 24 mm |

Coordenadas a partir do canto superior esquerdo da placa. Os furos dos jumpers são as vias de 0,8 mm.
Use fio rígido encapado (cabinho de rede serve); os de 24 V e 5 V podem ser fio nu se não encostarem em nada.

### Arquivos para fabricar (`../fabricacao/rev-a/`)

| Arquivo | Uso |
| --- | --- |
| `no-idc-B_Cu-transferencia.pdf` | Trilhas da face de baixo em preto, 1:1 em A4, **sem espelhar**, com marca no centro dos furos. Imprima a laser em papel glossy para a transferência térmica |
| `no-idc-F_Silk-transferencia.pdf` | Serigrafia da face dos componentes (contornos, referências, pads com furo e os 9 jumpers), **espelhada**, 1:1 em A4. Transfira na face sem cobre depois de furar, alinhando pelos furos |
| `no-idc-montagem-e-jumpers.pdf` | Vista de cima: posição dos componentes e dos 9 jumpers (vermelho) |
| `no-idc.drl` | Furação (Excellon), se for usar CNC |

Antes de transferir, imprima em papel comum, confira as medidas com régua (125 × 95 mm) e encaixe o
Heltec e um borne em cima do papel.

### Ferramentas
- `tools/gerar_pcb.py` + `tools/posicionamento.py`: geram a placa só com os componentes posicionados.
- `tools/rotear.py`: roteador automático (face simples + jumpers). Rodar de novo apaga ajustes manuais.
- Depois de mexer à mão no KiCad, o `.kicad_pcb` passa a ser a fonte.

## Próximos passos
1. ~~Revisar o esquemático e rodar o ERC~~ (0 erros, 26/11/2026).
2. ~~Medir o Heltec~~: fileiras a 22,86 mm (9 × 2,54), placa de 50 × 25,5 mm, pinos 1 do lado do USB.
3. ~~Rotear a placa~~ (face simples + 9 jumpers, DRC sem erros). Victor confere no KiCad 8.
4. Fazer a PCB caseira e conferir continuidade e curtos (24 V, 5 V, GND) antes de soldar.
5. Montar e testar por blocos: alimentação, DIs, relés, AIs (calibração de 2 pontos), teste completo.
