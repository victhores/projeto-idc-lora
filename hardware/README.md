# Hardware do no

Responsavel: Victor. Ferramenta: KiCad 8.

| Pasta | Conteudo |
| --- | --- |
| `pcb-node/` | Projeto KiCad (esquematico + layout) da placa-base onde o Heltec V3 encaixa |
| `calculos/` | Memoria de calculo: resistores das entradas, divisores 0-10 V, dissipacao, fonte |
| `fabricacao/` | Gerbers, BOM e arquivo de montagem de cada revisao enviada |
| `enclosure/` | Caixa 3D para trilho DIN (fonte + STL) |

Marco critico: PCI enviada para fabricacao ate 05/11/2026.

Blocos previstos (ver especificacao v2): fonte 24 V -> 5 V com protecao, 4 entradas digitais
isoladas por optoacoplador, 2 saidas digitais, 2 entradas analogicas 0-10 V com ADS1115,
footprint para saida analogica (MCP4725) e RS-485 (opcional).
