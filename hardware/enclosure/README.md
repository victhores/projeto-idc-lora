# Caixa do nó (encapsulamento impresso)

Desafio bônus "encapsulamento impresso" (+1 ponto, [`docs/requisitos.md`](../../docs/requisitos.md)).
Caixa impressa em 3D para a placa-base do nó, presa em trilho DIN de 35 mm.

> **Rev A.** A caixa segue o layout real da placa (`../pcb-node/no-idc.kicad_pcb`, PR #15):
> tamanho, furos de fixação, bornes, Heltec, relés, ADS1115 e LEDs vêm do KiCad pelo
> `extrair_layout.py`. A versão anterior (protótipo do Lucas, placa 100 × 70) foi substituída.

![Prévia da caixa](previa.png)

| Arquivo | Conteúdo |
| --- | --- |
| `encapsulamento.py` | modelo paramétrico em CadQuery (Python): a "fonte" da caixa |
| `extrair_layout.py` | lê a placa no KiCad e grava `layout_placa.json` (posições usadas pelo modelo) |
| `layout_placa.json` | posições reais da placa rev A, centradas na placa, USB do Heltec para X negativo |
| `previa.py` | gera `previa.png` sem precisar do VS Code |
| `stl/base.stl` | caixa aberta em cima; a placa parafusa em 4 postes; uma janela por borne nas paredes |
| `stl/tampa.stl` | fecha a base com 4 parafusos; janelas do OLED, furos dos LEDs, rasgos para a chave de fenda dos bornes, ventilação dos relés |
| `stl/clipe_din.stl` | encaixe no trilho DIN, parafusado embaixo da base |

## Medidas usadas (rev A)

| Item | Medida |
| --- | --- |
| Placa-base | 125 × 95 × 1,6 mm; furos M3 em (±58,5; −43,5), (58,5; 43,5) e (−2,5; 43,5) a partir do centro |
| Heltec WiFi LoRa 32 V3 | 50,2 × 25,5 mm em barras fêmeas de 8,5 mm, canto de cima à esquerda; USB-C para a parede da esquerda |
| Bornes KF301 (5,08 mm) | esquerda: J1 entrada 24 V, J2 saída 24 V; direita: J4/J5 DI1–DI4, J6/J7 DO1–DO2; embaixo: J8 AI1, AI2 |
| Relés SRD-05VDC-SL-C | 19 × 15,5 × 15,5 mm, perto da parede da direita |
| Módulo ADS1115 | 28 × 17 mm em soquete, no centro |
| Antena | SMA de painel na parede de cima, logo depois da ponta do Heltec (IPEX) |
| Caixa montada | 145 × 101 × 31 mm (sem o clipe) |

**Conferir com a placa na mão antes de imprimir a tampa:**

- **Janela do OLED** (`OLED_X`): a posição do display ao longo do Heltec é estimada (6 a 30 mm a partir da ponta do USB).
- **USB-C**: o conector fica cerca de 10 mm para dentro da parede (espaço dos pilares). A janela tem 13 × 8 mm para
  a capa do cabo entrar; cabo com capa muito grossa pode não alcançar.
- **Altura dos bornes** (`BORNE_ALT` = 10 mm) e do Heltec nas barras fêmeas (8,5 mm).

Se a placa mudar no KiCad: `/usr/bin/python3 extrair_layout.py` (precisa do módulo `pcbnew` do KiCad) e gerar os STL de novo.

## Gerar e visualizar

```bash
cd hardware/enclosure
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt   # uma vez
.venv/bin/python encapsulamento.py
.venv/bin/python previa.py          # imagem previa.png, sem VS Code
```

Com a extensão **OCP CAD Viewer** do VS Code aberta, aparece a montagem em 3D. `EXPLODIR = 0`
mostra a caixa fechada. `EXPORTAR = True` grava os STL em `stl/`, já na posição de impressão.

## Impressão (configuração recomendada para a GTMax3D)

| Parâmetro | Valor |
| --- | --- |
| Preenchimento | **15 %** (giroide ou grade) |
| Bico / camada | 0,4 mm / 0,2 mm |
| Paredes (perímetros) | **3**: deixam as paredes de 2 mm maciças; não usar menos |
| Camadas sólidas topo e fundo | 5 |
| Suporte | nenhum: os STL já estão na posição certa |
| Aderência | *brim* de 5 mm na base |
| Material | **PETG** (aguenta o calor do painel e não trinca no clipe); PLA só para protótipo |
| Filamento | cerca de 110 g para as três peças (paredes de 2 mm saem quase maciças) |

Imprimir **o clipe primeiro**: é rápido e testa o encaixe no trilho antes de gastar filamento na caixa.

## Montagem

| Item | Qtd. |
| --- | --- |
| Parafuso M3 × 6 mm (placa nos postes) | 4 |
| Parafuso M3 × 10 mm cabeça chata (tampa, furos escareados) | 4 |
| Parafuso M3 × 10 mm + porca (clipe na base) | 2 |
| Conector SMA fêmea de painel + cabo IPEX → SMA (antena para fora) | 1 |

Para encaixar no trilho: apoiar o gancho fixo numa aba e empurrar o outro lado até a trava estalar.
Para soltar: puxar a haste flexível com uma chave de fenda.
