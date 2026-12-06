# Caixa do nó (encapsulamento impresso)

Desafio bônus "encapsulamento impresso" (+1 ponto, [`docs/requisitos.md`](../../docs/requisitos.md)).
Caixa impressa em 3D para a placa-base do nó, presa em trilho DIN de 35 mm.

> **Rev B da caixa (03/12/2026).** Feita para a placa rev A **com o Heltec no footprint correto (U2)**,
> lida de `../pcb-node/no-idc.kicad_pcb` (versão de 02/12 com U2 e 8 jumpers). Posições dos furos, Heltec,
> bornes, relés, LEDs e de todos os componentes vêm do KiCad pelo `extrair_layout.py`, e o
> `encapsulamento.py` confere que nenhum componente encosta na caixa.

![Prévia da caixa](previa.png)

![Vista de cima: cortes da tampa (vermelho) e da base sobre a placa](vista-de-cima.png)

## Arquivos

| Arquivo | Conteúdo |
| --- | --- |
| `gcode/caixa-no-*-PLA.gcode`, `gcode/caixa-no-*-ABS.gcode` | **prontos para imprimir na GTMax3D Core A2v2** (mesa 220 × 220, Marlin, filamento 1,75 mm, bico 0,4), em PLA ou ABS |
| `gcode/caixa-no-*-PLA-rapida-0.28.gcode`, `-0.32.gcode` | versões rápidas em PLA (camadas de 0,28/0,32 mm; base em ~3h40–3h53, tampa em ~1h57) |
| `gcode/prusaslicer-PLA.ini`, `gcode/prusaslicer-ABS.ini` | configurações do PrusaSlicer usadas para fatiar, em PLA e em ABS |
| `stl/base.stl`, `stl/tampa.stl`, `stl/clipe_din.stl` | peças já na posição de impressão, sem suporte |
| `encapsulamento.py` | modelo paramétrico em CadQuery: gera os STL e confere interferências |
| `extrair_layout.py` | lê o `.kicad_pcb` direto (KiCad 7 a 10, não precisa do KiCad instalado) e grava `layout_placa.json` |
| `previa.py`, `vista_de_cima.py` | geram `previa.png` e `vista-de-cima.png` |

## O que mudou da rev A para a rev B

| Problema na rev A | Correção na rev B |
| --- | --- |
| Feita para a placa com as barras do Heltec trocadas (antes do U2) | Lê o U2 novo: J3 em cima, J2 embaixo; ADS1115 na posição nova |
| USB-C ficava ~9 mm para dentro da parede: o cabo não alcançava | Folga de 1 mm entre placa e parede; rasgo aberto em cima de 14 mm, a capa do cabo encosta no conector. A tampa tem uma língua que fecha o rasgo por cima |
| Altura do Heltec sem o espaçador plástico da barra macho (2,5 mm): USB e OLED 2,5 mm mais altos que o modelado | Pilha correta: barra fêmea 8,5 + espaçador 2,5 + placa do Heltec |
| Janela do OLED "estimada" (6 a 30 mm do USB) | Área visível medida no pinout oficial da Heltec V3 (15 a 41 mm do pino 1, deslocada 1,6 mm para a J3), com chanfro de 1 mm por fora |
| Clipe com o trilho ao longo da largura: num trilho horizontal a caixa ficava em pé e o OLED de lado | Trilho ao longo do comprimento: caixa deitada, OLED e rótulos legíveis; gancho em cima (lado da antena), trava embaixo |
| Cabeça dos parafusos do clipe 3 mm acima do fundo, embaixo das pontas soldadas | Parafusos de cabeça chata escareados, rente ao fundo |
| LEDs a 15 mm de profundidade, difíceis de ver | Guias de luz: tubos da tampa até 3,5 mm acima de cada LED |
| Sem acesso aos botões | Furos guia para PRG e RST do Heltec (apertar com clipe/palito) |
| Sem identificação | Rótulos gravados na tampa em cada borne (+24/0V, DI1–DI4/COM, COM/NA/NF, AI1/AI2/0V) |
| Tampa só apoiada | Saia de encaixe de 3 mm por dentro das paredes |
| Conferência só de bornes e relés | Todos os 82 componentes do KiCad com alturas típicas, o cabo USB-C e a SMA: interseção zero |

## Medidas (rev B)

| Item | Medida |
| --- | --- |
| Caixa montada | 132 × 102 × 31 mm (sem o clipe; as torres das quinas saem 2,8 mm) |
| Placa-base | 125 × 95 × 1,6 mm, 1 mm de folga para as paredes; postes de 5 mm nos furos H1–H4 |
| Espaço acima da placa | 20 mm até a tampa (relé 15,5 mm; OLED a ~16 mm) |
| Paredes / fundo / tampa | 2,4 / 2,4 / 2,0 mm |
| Antena | SMA fêmea de painel (furo 6,6 mm) na parede de cima, 14 mm acima da placa |

**Conferir com a placa na mão antes de imprimir:**

- **Tamanho da placa cortada.** A folga é de 1 mm por lado: se a placa passou de 126 × 96 mm, aumente `FOLGA`.
- **Altura do Heltec.** O modelo usa barra fêmea de 8,5 mm + espaçador de 2,5 mm. Outra altura muda a do USB-C
  (o rasgo aceita ±3 mm) e a do OLED.
- **C6 embaixo do Heltec.** O capacitor de disco pode chegar a ~9 mm e o conector de bateria do Heltec fica embaixo
  da placa dele, perto do USB: solde o C6 deitado/rente.
- **C7 junto do módulo ADS1115.** O eletrolítico de 5 mm (~12 mm de altura) fica na borda do módulo deitado; se
  encostar, deite o C7.

## Impressão

G-codes em `gcode/` para a **GTMax3D Core A2v2** do laboratório, fatiados no PrusaSlicer 2.7 com a configuração
de máquina do tutorial do professor (UNIFESP, G. A. Christ, jul/2023): mesa 220 × 220 × 220 mm, origem no canto,
mesa aquecida, Marlin, bico 0,4, filamento 1,75 mm, e o *Start/End G-code* dele. A peça fica no centro da mesa (110, 110).

| Peça | Tempo estimado | Filamento |
| --- | --- | --- |
| `caixa-no-clipe_din-PLA.gcode` | 25 min | ~5 g |
| `caixa-no-tampa-PLA.gcode` | 3 h 20 min | ~35 g |
| `caixa-no-base-PLA.gcode` | 6 h 15 min | ~71 g |

| Parâmetro | Valor |
| --- | --- |
| Material | PLA 1,75 mm, bico 210/205 °C, mesa 60 °C |
| Camada | 0,2 mm (primeira 0,25 mm) |
| Paredes | 3 perímetros, 5 camadas em cima e 4 embaixo |
| Preenchimento | 15 % giroide |
| Suporte | nenhum |
| Aderência | brim de 4 mm na base e 3 mm na tampa |
| Retração | 3 mm a 40 mm/s, com Z hop de 0,2 mm |

O início aquece mesa e bico e espera (M190/M109) e depois roda o bloco do professor: `G28`, auto nivelamento
`G29 V4 T`, purga de 30 mm em X = −8 e os movimentos para soltar a purga. O fim recolhe o bico, desliga tudo e apita.
O tutorial manda aquecer antes de purgar implicitamente (o Cura insere o aquecimento); aqui ele foi posto no
começo do bloco para a purga não sair com o bico frio. **Imprima o clipe primeiro**: é rápido e testa o encaixe
no trilho. Leve o G-code ao cartão SD pelo computador e imprima com o professor presente, como pede o tutorial.

O perfil do tutorial é "Cura ABS Qmedia" (camada 0,15 mm). Há G-codes em **PLA** e em **ABS** (abaixo), ambos a
0,2 mm; também dá para abrir os STL no Cura com o perfil do professor (já estão na posição certa, sem suporte).
Para PETG (aguenta mais calor no painel), abra os STL no slicer da impressora com o perfil de PETG dela.

### Em ABS

Arquivos `gcode/caixa-no-*-ABS.gcode`, fatiados com `gcode/prusaslicer-ABS.ini` (mesmo start/end G-code do professor,
camada 0,2 mm, 15 % giroide, 3 perímetros):

| Peça | Tempo estimado | Filamento |
| --- | --- | --- |
| `caixa-no-clipe_din-ABS.gcode` | 28 min | ~4 g |
| `caixa-no-tampa-ABS.gcode` | 3 h 32 min | ~30 g |
| `caixa-no-base-ABS.gcode` | 6 h 42 min | ~60 g |

| Parâmetro | ABS |
| --- | --- |
| Bico | 245 °C na 1ª camada, 240 °C depois |
| Mesa | 100 °C |
| Ventoinha | desligada; 15 % só em camadas muito rápidas e 40 % nas pontes (janelas dos bornes), nunca nas 3 primeiras camadas |
| Aderência | brim de 8 mm na base, 5 mm na tampa, 3 mm no clipe; saia de 3 camadas a 6 mm |
| Velocidade | 1ª camada 15 mm/s, perímetro externo 25 mm/s (o resto igual ao PLA) |

O ABS empena e trinca com corrente de ar: imprima com a impressora fechada ou longe de ventilador/ar-condicionado,
com a mesa limpa (álcool isopropílico) e espere a mesa esfriar antes de tirar a base. Ventile a sala (o ABS solta
cheiro e vapores). As versões rápidas (0,28/0,32 mm) existem só em PLA.

## Montagem

| Item | Qtd. |
| --- | --- |
| Parafuso M3 × 6 mm autoatarraxante (placa nos postes) | 4 |
| Parafuso M3 × 10 mm cabeça chata (tampa, nas torres das quinas) | 4 |
| Parafuso M3 × 8 mm cabeça chata + porca (clipe, colocados por dentro da base antes da placa) | 2 |
| Conector SMA fêmea de painel + cabo IPEX (U.FL) → SMA (antena para fora) | 1 |

Ordem: clipe na base → SMA na parede → placa nos postes → IPEX no Heltec → tampa.
Para encaixar no trilho: apoiar o gancho (lado da antena) na aba de cima e empurrar a parte de baixo até a trava
estalar. Para soltar: puxar a haste por baixo com uma chave de fenda.

## Gerar de novo

```bash
cd hardware/enclosure
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt   # uma vez
python3 extrair_layout.py ../pcb-node/no-idc.kicad_pcb    # se a placa mudar
.venv/bin/python encapsulamento.py      # confere interferências e grava os STL
.venv/bin/python previa.py && .venv/bin/python vista_de_cima.py
prusa-slicer --export-gcode --load gcode/prusaslicer-PLA.ini --center 110,110 -o gcode/caixa-no-base-PLA.gcode stl/base.stl
```

`encapsulamento.py --ver` mostra a montagem no OCP CAD Viewer do VS Code.
