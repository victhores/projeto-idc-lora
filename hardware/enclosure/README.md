# Caixa do nó (encapsulamento impresso)

Desafio bônus "encapsulamento impresso" (+1 ponto, [`docs/requisitos.md`](../../docs/requisitos.md)).
Caixa impressa em 3D para a placa-base do nó, presa em trilho DIN de 35 mm.

> **Protótipo.** As medidas dos componentes são de catálogo e as posições na placa são estimadas,
> porque o layout da placa ainda não existe no KiCad. Serve para testar impressão, encaixe no trilho
> e montagem. Quando a placa estiver pronta, trocar as medidas no script e gerar os STL de novo.

| Arquivo | Conteúdo |
| --- | --- |
| `encapsulamento.py` | modelo paramétrico em CadQuery (Python): a "fonte" da caixa |
| `stl/base.stl` | caixa aberta em cima; a placa parafusa em 4 postes |
| `stl/tampa.stl` | fecha a base com 4 parafusos; janelas para o OLED, LEDs e bornes; ventilação |
| `stl/clipe_din.stl` | encaixe no trilho DIN, parafusado embaixo da base |

## Medidas usadas (provisórias)

| Item | Medida |
| --- | --- |
| Placa-base | 100 × 70 × 1,6 mm, furos M3 a 4 mm das bordas |
| Heltec WiFi LoRa 32 V3 | 50,2 × 25,5 mm, em barras fêmeas de 8,5 mm; USB-C para a parede da esquerda |
| Relé SRD-05VDC-SL-C | 19 × 15,5 × 15,5 mm |
| Módulo ADS1115 | 28 × 17 mm |
| Bornes KF301 (5,08 mm) | 8 vias numa borda (24 V, DI1–DI4, COM), 9 na outra (AI, DO) |
| Trilho DIN | TS35 × 7,5 |
| Caixa montada | 120 × 76 × 31 mm (sem o clipe) |

## Gerar e visualizar

```bash
cd hardware/enclosure
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt   # uma vez
.venv/bin/python encapsulamento.py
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
| Filamento | cerca de 70 g para as três peças |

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

## Para a versão final

Com o layout da placa no KiCad, conferir e trocar no `encapsulamento.py`:

1. **Seção 1:** tamanho da placa, furos de fixação e altura do componente mais alto.
2. **Seção 4:** posição do Heltec, relés, ADS1115, bornes e LEDs.
3. **Seção 5:** aberturas dos fios, do USB e da antena nas paredes.
4. **Seção 6:** janelas da tampa (OLED, LEDs, bornes).
