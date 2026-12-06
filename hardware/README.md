# Hardware do nó

Responsável: Victor. Ferramenta: KiCad (projeto no formato do KiCad 7; layout conferido no KiCad 9).

| Pasta | Conteúdo |
| --- | --- |
| `pcb-node/` | Projeto KiCad (esquemático + layout roteado `no-idc.kicad_pcb`), BOM (`bom.csv`) e relatórios de ERC/DRC da placa-base onde o Heltec V3 encaixa |
| `calculos/` | Memória de cálculo: resistores das entradas, divisores 0–10 V, dissipação, fonte |
| `fabricacao/rev-a/` | Arquivos para fazer a placa em casa: PDFs de transferência térmica (cobre e serigrafia, A4 1:1), PDF de montagem e jumpers e furação (`no-idc.drl`) |
| `enclosure/` | Caixa impressa em 3D para trilho DIN: modelo paramétrico, STL e G-codes prontos (PLA e ABS) |

PCB feita em casa (face simples, 8 jumpers).

Levantamento completo (blocos, pinos, BOM, próximos passos): [`pcb-node/README.md`](pcb-node/README.md).
Resumo: fonte 24 V → 5 V chaveada com proteção, 4 entradas digitais isoladas por PC817,
2 saídas a relé com jumper PNP/NPN/contato seco, 2 entradas analógicas 0–10 V com ADS1115.
A saída analógica (MCP4725) e o RS-485 da fase 2 continuam no esquemático, mas ficaram fora da placa na rev A.
