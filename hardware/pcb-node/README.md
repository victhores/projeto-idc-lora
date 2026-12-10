# Placa-base do nó (rev A)

Placa onde o Heltec WiFi LoRa 32 V3 encaixa. Ela recebe 24 V do painel e entrega ao nó
4 entradas digitais isoladas, 2 saídas a relé e 2 entradas analógicas 0–10 V. A fase 2 (saída 0–10 V e
RS-485/Modbus) continua no esquemático, mas ficou fora da placa na rev A (seção 6).

| Arquivo | O que é |
| --- | --- |
| `no-idc.kicad_pro` / `no-idc.kicad_sch` | Projeto KiCad. Abre no KiCad 8 (o arquivo está no formato do KiCad 7, que o 8 converte ao salvar) |
| `no-idc.pdf` | Esquemático em PDF, para revisar sem abrir o KiCad |
| `no-idc.kicad_pcb` | Layout roteado (face simples + 8 jumpers) |
| `ERC.rpt`, `DRC.rpt` | Relatórios de verificação gerados pelo KiCad (ver "Próximos passos") |
| `lib/`, `fp-lib-table`, `sym-lib-table` | Bibliotecas de símbolos e footprints do projeto |
| `bom.csv` | Lista de materiais agrupada, gerada junto com o esquemático |
| `tools/gerar_esquematico.py` | Script que gerou o esquemático a partir da lista de ligações. Depois da revisão, o `.kicad_sch` vira a fonte e o script só serve para recomeçar |
| `../calculos/README.md` | Memória de cálculo de cada bloco |

O esquemático está no estilo "por rótulos": cada componente tem os pinos ligados a rótulos com
o nome da rede (ex.: `DI1_LOG`), e componentes com o mesmo rótulo estão ligados. A
conectividade foi conferida exportando o netlist com o `kicad-cli` e comparando pino a pino
com a lista de ligações (0 divergências).

## Diagrama de blocos

```mermaid
flowchart TB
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
    DIIN --> OPTO -- "GPIO 4, 5, 6, 7" --> ESP
    ESP -- "GPIO 47, 48" --> RELE --> DOOUT
    AIIN --> DIV --> ADS -- "I2C GPIO 33/34" --> ESP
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
- **Monitor do 24 V:** divisor 100k/10k no canal A2 do ADS1115, previsto para o diagnóstico RF17. O
  firmware ainda não lê esse canal (só A0 e A1).
- **Borne "24V AUX":** 24 V já protegido, para alimentar sensores ou o COM dos relés.
- **Na placa montada para a demo** U1, D1, D2, D3 e F1 não foram montados e a placa é alimentada
  com 5 V externos. Ver [Montagem de demonstração](#montagem-de-demonstração-adaptações-por-falta-de-componentes).

### 2. Heltec V3, I2C e expansão
- O Heltec encaixa em duas barras fêmeas 1x18. Assim ele sai da placa para gravar ou trocar.
- **Medidas do Heltec** (feitas com paquímetro antes do layout, porque o manual não traz): fileiras a
  22,86 mm. A antena fica para fora da borda da placa e sem cobre embaixo dela.
- Barra de expansão J12 de 8 pinos, na mesma ordem da barra J3 do Heltec para a trilha não cruzar na
  placa face simples: GND, 3V3, IO46, IO45, IO42, IO41, IO39, IO3.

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
- A meta de erro ≤ 1 % (V04) pede calibração de 2 pontos (0 V e 10 V) para corrigir a tolerância dos
  resistores. **Ainda não implementada:** o firmware usa o fator teórico fixo `AI_FATOR = 3,2` (`pinos.h`).

### 6. Fase 2 (fora da placa na rev A)

Na rev A caseira (face simples) estes blocos ficaram **fora da PCB**: os símbolos continuam no
esquemático, mas com "não colocar na placa". Para voltar com eles, mude `FASE2_NA_PLACA = True` em
`tools/gerar_esquematico.py`.

- **Saída 0–10 V:** módulo MCP4725 + LM358 alimentado em 24 V com ganho 3 (3,3 V → 9,9 V).
- **RS-485:** MAX3485 (3,3 V), terminação de 120 Ω por jumper, para Modbus RTU.
- Ficaram fora da rev A para caber na placa caseira de face simples; voltam numa próxima revisão.

## Mapa de pinos do Heltec V3

Pinos conferidos no manual oficial (HTIT-WB32LA_V3 Rev 1.1). A Heltec recomenda para uso externo
os GPIOs 1, 2, 4–7, 19, 20, 47 e 48. Evitamos 35–38, 26, 21 (reset do OLED), 0 (botão),
35/36 (LED e Vext), 37/1 (leitura de bateria) e 43/44 (USB-serial).

| Função | GPIO | Barra/pino do Heltec | Obs. |
| --- | --- | --- | --- |
| DI1..DI4 | 4, 5, 6, 7 | J3-15..J3-18 | Lógica invertida. Barra de cima, de frente para os PC817 |
| DO1, DO2 | 47, 48 | J2-13, J2-14 | Barra de baixo, do lado dos relés |
| I2C SDA / SCL | 33 / 34 | J2-12 / J2-11 | `Wire1`; logo acima dos pinos SDA/SCL do soquete do ADS. 33/34 estão livres no ESP32-S3FN8 do V3 (sem PSRAM) |
| ALERT do ADS1115 | não ligado | — | O firmware não usa; continua no pino ALRT do módulo |
| RS-485 TX / RX / DE | 19 / 20 / 40 | J2-18 / J2-17 / J3-9 | Fase 2 |
| Expansão | 3, 39, 41, 42, 45, 46 | J3-14, J3-10, J3-8, J3-7, J3-6, J3-5 | 3, 45 e 46 são de strapping: não forçar nível no boot |

| 5 V (entrada) | — | J2-2 | Via 1N5819 |
| 3V3 (saída do LDO do Heltec) | — | J3-2, J3-3 | Alimenta o ADS1115 (pull-ups externos e MAX3485 ficaram fora da rev A) |
| GND | — | J2-1, J3-1 | |

Os pinos de DI, DO e I2C foram trocados de barra em 02/12/2026 (antes: DI 47, 48, 33, 34; DO 4, 5;
I2C 41/42). Com o Heltec na orientação certa, DIs e DOs se cruzavam e a placa precisava de 13 jumpers;
agora são 8. O `firmware/no-gateway/lib/protocolo/pinos.h` tem as duas pinagens: a da placa (ambiente
`node`) e a antiga, de protoboard (ambiente `node_protoboard`).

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
componentes na face de cima, trilhas na face de baixo (B.Cu) e **8 jumpers de fio** por cima (as trilhas
em F.Cu). Isolação de 0,4 mm. O `DRC.rpt` versionado (02/12/2026, 20:55) registra 1 violação (`copper_edge_clearance`
numa cota em B.Cu), 4 ligações faltando (ilhas do plano de GND) e 4 avisos de footprint (furos H1–H4):
confira no KiCad se ainda valem antes de fabricar uma nova placa. Plano de GND em
B.Cu com 1 mm de isolação e quinas arredondadas (`tools/plano_terra.py`), 1 mm para dentro da borda, sem GND no
lado de campo das DIs e nos contatos dos relés. Espessura mínima de 1,5 mm (sem filetes nem pontas que
parecem falha na impressão) e pads de GND ligados direto no plano, sem raios de alívio térmico. Se
preencher o plano de novo no KiCad (tecla B), use esses mesmos ajustes.

**Heltec (U2):** símbolo e footprint do WiFi LoRa 32 V3 em `lib/` (`Heltec_LoRa32`, tabelas `sym-lib-table`
e `fp-lib-table` do projeto). Com o display para cima e o USB para a esquerda, a barra **J3** (3V3, DIs,
expansão) fica **em cima** e a **J2** (5V, I2C, DOs) **embaixo**, como no pinout oficial da Heltec. A versão
anterior tinha as duas barras trocadas.

| Região | O que tem |
| --- | --- |
| Alto, à esquerda | Heltec (U2) com o USB na borda esquerda (para gravar com a placa montada) e o IPEX da antena voltado para o centro; barra de expansão J12 logo acima da J3. Embaixo do Heltec só componentes baixos (R4, R5, C6). Nenhum jumper passa embaixo do Heltec nem do módulo ADS |
| Embaixo do Heltec | D3/C7 (5 V do Heltec) e soquete do ADS1115 (J13). Divisores e grampos das AIs logo abaixo do módulo; o monitor do 24 V (R2, R3, C5) à direita dele |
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
| 1 | GND | 51,9; 38,9 | 55,9; 34,9 | 6 mm |
| 2 | DO1_CTL | 73,2; 43,9 | 73,2; 62,7 | 19 mm |
| 3 | +24V | 65,2; 47,4 | 67,9; 44,7 | 4 mm |
| 4 | VMON_24V | 59,9; 47,7 | 62,9; 50,7 | 4 mm |
| 5 | +3V3 | 21,9; 53,9 | 35,4; 61,9 | 21 mm (com 2 dobras) |
| 6 | DO1_COIL | 76,9; 55,2 | 79,9; 52,2 | 4 mm |
| 7 | +24V | 31,2; 66,2 | 33,9; 68,9 | 4 mm |
| 8 | +5V | 85,4; 87,2 | 88,2; 84,4 | 4 mm |

Coordenadas a partir do canto superior esquerdo da placa. Os furos dos jumpers são as vias de 0,8 mm.
Use fio rígido encapado (cabinho de rede serve); os curtos de 4 mm podem ser perna de resistor cortada.
Solde os jumpers antes dos componentes que ficam por cima deles (R31 no caso do jumper 2).

**Furos:** só 3 brocas para os componentes (`tools/padronizar_furos.py`): 0,8 mm (resistores,
capacitores, 1N4148, LEDs, BC337, PC817, vias dos jumpers), 1,0 mm (barras de pinos, Heltec, ADS, PTC,
regulador, bobina dos relés, 1N5819, zeners, P6KE) e 1,3 mm (bornes, contatos dos relés, 1N5822).
Fixação: 3,2 mm (M3).

### Arquivos para fabricar (`../fabricacao/rev-a/`)

| Arquivo | Uso |
| --- | --- |
| `no-idc-B_Cu-transferencia.pdf` | Trilhas da face de baixo em preto, 1:1 em A4, **sem espelhar**, com os furos no diâmetro real (0,8 / 1,0 / 1,3 / 3,2 mm) em branco. Imprima a laser em papel glossy para a transferência térmica |
| `no-idc-F_Silk-transferencia.pdf` | Serigrafia da face dos componentes (contornos, referências, pads com furo e os 8 jumpers), **espelhada**, 1:1 em A4. Transfira na face sem cobre depois de furar, alinhando pelos furos |
| `no-idc-cobre-e-serigrafia-A4-1para1.pdf` | Os dois anteriores lado a lado numa A4 deitada, 1:1, com régua de 100 mm: uma impressão só no papel fotográfico |
| `no-idc-montagem-e-jumpers.pdf` | Vista de cima: posição dos componentes e dos 8 jumpers (vermelho) |
| `no-idc.drl` | Furação (Excellon), se for usar CNC. Usa só 4 brocas: 0,8, 1,0, 1,3 e 3,2 mm |

Antes de transferir, imprima em papel comum, confira as medidas com régua (125 × 95 mm) e encaixe o
Heltec e um borne em cima do papel.

### Ferramentas
- `tools/gerar_pcb.py` + `tools/posicionamento.py`: geram a placa só com os componentes posicionados.
- `tools/rotear.py`: roteador automático (face simples + jumpers). Rodar de novo apaga ajustes manuais.
  A rev A saiu com `FTURN=100`, semente 0, 45 iterações, custo de via 300, crescimento 1,3 (8 jumpers).
  Ele não põe jumper embaixo do Heltec nem do módulo ADS.
- `tools/padronizar_furos.py`: deixa os furos em 3 brocas (0,8 / 1,0 / 1,3 mm).
- `tools/alisar_trilhas.py`: troca os degraus da grade do roteador por retas a 0°, 45° ou 90°, saindo do centro dos pads, com o
  menor número de quinas e curvas de 90° chanfradas em duas de 45° (sem ângulos quebrados nem
  cantos agudos), respeitando a isolação.
  Rodar depois do `rotear.py` e antes do `plano_terra.py`.
- `tools/ajustar_serigrafia.py`: afasta as referências de pads e contornos.
- `tools/plano_terra.py`: plano de GND em B.Cu com as áreas sem cobre.
- Depois de mexer à mão no KiCad, o `.kicad_pcb` passa a ser a fonte.

## Montagem de demonstração: adaptações por falta de componentes

A placa rev A montada para a apresentação (04/12/2026) **não é idêntica ao projeto**. Os itens
abaixo não chegaram a tempo e a placa foi adaptada para funcionar sem eles. O esquemático, o
layout e a BOM continuam descrevendo a placa completa; esta seção registra só o que mudou na
montagem.

### Componentes que ficaram de fora

| Ref. | Componente | Função no projeto | O que foi feito |
| --- | --- | --- | --- |
| U1 | Regulador chaveado K7805-1000R3 (SIP-3) | 24 V → 5 V | Não montado. A placa recebe 5 V prontos de uma fonte externa. |
| D3 | Schottky 1N5819 | Leva o +5V ao pino 5V do Heltec e bloqueia retorno para a USB | Substituído por um **fio** (pad 1 `+5V_HELTEC` ↔ pad 2 `+5V`). |
| D1 | Schottky 1N5822 | Proteção contra inversão de polaridade | Não montado (fio no lugar só na opção B, abaixo). |
| D2 | TVS P6KE33CA | Proteção contra surtos | Não montado. |
| F1 | PTC 0,75 A 60 V | Proteção contra curto | Não montado (fio no lugar só na opção B, abaixo). |
| H1–H4 | Parafuso M3 + espaçador | Fixação na caixa | Não chegaram: parafuso direto nos pinos da base da caixa ou espaçadores impressos. |

Já previsto no projeto, e não é adaptação: os pull-ups R21–R24 das entradas digitais não são
montados, porque o firmware usa o pull-up interno (`INPUT_PULLUP`).

### Como a placa é alimentada

**Opção A (a usada na demo): 5 V direto no trilho +5V.**
- Fonte externa **regulada de 5 V, 1 A ou mais** (Heltec + 2 relés ≈ 300 mA; pico de Wi-Fi na OTA ≈ 400 mA a mais).
- **+5 V no pad 3 do U1** e **GND no pad 2 do U1**. Os pads do C3 (47 µF) estão nas mesmas
  redes (+5V e GND) e também servem.
- **Fio no lugar do D3**, senão os 5 V não chegam ao pino 5V do Heltec.
- U1, D1, D2 e F1 ficam vazios. **Não ligar nada no borne J1 (ENTRADA 24 V)** nessa opção: sem
  o U1, o que entra ali não chega ao +5V.

**Opção B (alternativa): 5 V pelo borne J1.** Só se for mais prático usar o borne de entrada.
- Fio no lugar do **F1** e fio no lugar do **D1**.
- Fio entre o **pad 1 e o pad 3 do U1** (liga a rede `+24V` direto ao `+5V`).
- Fio no lugar do **D3**, como na opção A.
- Ligar **somente 5 V** no J1, conferindo o + e o −. Não há proteção nenhuma: sem o D1, ligar
  invertido queima a placa; e como `+24V` e `+5V` viram a mesma rede, **24 V nesse borne
  queimam o Heltec, o ADS1115 e os relés**.
- Nessa opção o borne "24V AUX" (J2) e os jumpers JP2/JP3 na posição 24V passam a entregar 5 V.

### Cuidados (valem para as duas opções)
- **Nunca ligar a USB do Heltec e a fonte externa ao mesmo tempo.** Com o fio no lugar do D3,
  as duas fontes ficam em paralelo e a fonte pode mandar corrente para a USB do PC. Para gravar
  o firmware ou usar o monitor serial, desligue a fonte e use só a USB.
- **Relés:** usar como contato seco, sem shunt nos JP2/JP3. O modo "24V" depende de ter 24 V na
  placa, o que não existe nessa montagem.
- **Entradas digitais:** continuam precisando de **12 a 24 V** entre DIx e COM. 5 V não passam
  do zener de 8,2 V (a entrada só liga acima de ~11 V). O lado de campo é isolado, então essa
  tensão pode vir de outra fonte.
- **Monitor do 24 V (A2 do ADS1115):** lê 0 V na opção A e ~5 V na opção B. É o esperado (e o
  firmware atual não usa essa leitura).
- **Entradas analógicas, LoRa, OLED e OTA:** funcionam normalmente; o ADS1115 é alimentado
  pelos 3V3 do Heltec.

### O que a montagem de demonstração perde
- Não aceita 24 V de painel, que é a alimentação prevista no projeto.
- Sem proteção contra inversão de polaridade, surto ou curto na alimentação.
- Sem isolamento entre a USB e a fonte (o D3 virou fio).

### Para voltar à placa completa
Tirar os fios de D3 (e de F1, D1 e U1 1–3, se a opção B foi usada), desligar a fonte de 5 V dos
pads do U1/C3 e montar U1, D1, D2, D3 e F1 conforme a BOM. Depois disso, alimentar só pelo J1
com 12 a 24 V. Antes de ligar, medir que não há curto entre +24V, +5V e GND.

## Próximos passos
1. ~~Revisar o esquemático e rodar o ERC~~ (0 erros em 26/11/2026; o `ERC.rpt` de 02/12/2026 registra 1 erro
   e 20 avisos, depois da troca de pinos: o erro é `pin_to_pin` entre `#FLG05` e o 3V3 do U2).
2. ~~Medir o Heltec~~: fileiras a 22,86 mm (9 × 2,54), placa de 50 × 25,5 mm, pinos 1 do lado do USB.
3. ~~Rotear a placa~~ (face simples + 8 jumpers; ver o `DRC.rpt` acima). Heltec com as barras na ordem do pinout oficial (02/12/2026).
4. Fazer a PCB caseira e conferir continuidade e curtos (24 V, 5 V, GND) antes de soldar.
5. Montagem de demonstração feita sem U1, D1, D2, D3 e F1 (ver seção acima). Montar e testar por blocos: alimentação, DIs, relés, AIs (calibração de 2 pontos, ainda a implementar no firmware), teste completo.
