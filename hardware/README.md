# Hardware do no

Responsavel: Victor. Ferramenta: KiCad 8.

| Pasta | Conteudo |
| --- | --- |
| `pcb-node/` | Projeto KiCad (esquematico + layout) da placa-base onde o Heltec V3 encaixa |
| `calculos/` | Memoria de calculo: resistores das entradas, divisores 0-10 V, dissipacao, fonte |
| `fabricacao/` | Gerbers, BOM e arquivo de montagem de cada revisao enviada |
| `enclosure/` | Caixa 3D para trilho DIN (fonte + STL) |

Entrega final: 04/12/2026. PCB feita em casa (face simples).

Levantamento completo (blocos, pinos, BOM, proximos passos): [`pcb-node/README.md`](pcb-node/README.md).
Resumo: fonte 24 V -> 5 V chaveada com protecao, 4 entradas digitais isoladas por PC817,
2 saidas a rele com jumper PNP/NPN/contato seco, 2 entradas analogicas 0-10 V com ADS1115,
footprints para saida analogica (MCP4725) e RS-485 (fase 2).
