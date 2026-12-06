# Requisitos

Versão 3 (06/12/2026). A versão 2 (22/10/2026) foi aprovada pela equipe; a 3 acrescenta a coluna de
situação e registra as mudanças de 19/11 (RF12 e RNF11, ver a decisão 15 em
[`decisoes-tecnicas.md`](decisoes-tecnicas.md)). **MVP** garante a nota base; **F2** entra se sobrar tempo.

Situação: **feito** (implementado e em uso), **parcial**, **mudou** (requisito revisto), **não feito**,
**sem registro** (pode funcionar, mas não há medição ou evidência guardada em `docs/evidencias/`).

## Critérios do professor

| Critério | Pontos | Situação |
| --- | --- | --- |
| Projeto e confecção da PCI | 3 | projeto rev A roteado e arquivos de fabricação em `hardware/` |
| Apresentação e arguição individual (com a contribuição de cada membro) | 3 | — |
| Validação da etapa de nuvem com MQTT | 2 | feito: Mosquitto + Node-RED, acessível pela internet |
| Validação de circuito | 1 | sem registro |
| Documentação | 1 | este repositório |
| Desafios: OTA, banco de dados, encapsulamento impresso | +1 cada | OTA feita e demonstrada; banco feito; caixa com G-codes prontos |

Obrigatórios (sem eles o projeto conta como não entregue): levantamento de requisitos, git,
Node-RED, LoRa, documentação da PCI, apresentação com evidências de funcionamento.

## Funcionais

| ID | Requisito | Prioridade | Situação |
| --- | --- | --- | --- |
| RF01 | 4 entradas digitais 24 Vcc isoladas por nó | MVP | feito (PC817 + firmware) |
| RF02 | 2 saídas digitais 24 Vcc por nó | MVP | feito (relés) |
| RF03 | 2 entradas analógicas 0–10 V via ADC externo (ADS1115) | MVP | feito |
| RF04 | 1 saída analógica 0–10 V via DAC (MCP4725 + amp-op) | F2 | não feito (fora da placa rev A) |
| RF05 | ID único por nó (MAC) e anúncio ao gateway ao ligar | MVP | feito (nodeId do MAC; STATUS de boot e INFO com a versão) |
| RF06 | Telemetria periódica (10 s, configurável) e por evento de entrada digital | MVP | parcial: 10 s ± 1 s e por evento; o período só muda recompilando |
| RF07 | Execução de comandos com ACK | MVP | feito (`cmd/ack`) |
| RF08 | Gateway valida, remove duplicados e publica em MQTT | MVP | feito (lora-ponte) |
| RF09 | Nó offline após 3 períodos sem mensagem | MVP | feito (~33 s) |
| RF10 | Fila de comandos com até 3 retransmissões | MVP | feito |
| RF11 | Painel por nó no Node-RED, gerado pelo cadastro | MVP | feito (página Nó, pelas tabelas `no` e `canal`) |
| RF12 | Nome, descrição e unidade das tags editáveis sem firmware | MVP | mudou: editáveis por SQL do administrador; a edição pelo painel foi retirada em 19/11 (decisão 15) |
| RF13 | Estado de conexão, RSSI/SNR e último contato por nó | MVP | feito (Visão geral e Ao vivo) |
| RF14 | Escrita de saídas pelo dashboard com confirmação | MVP | feito (página Ao vivo) |
| RF15 | Parâmetros do nó alteráveis pela interface | F2 | não feito |
| RF16 | Histórico em banco de dados com gráfico de tendência | MVP (bônus) | feito (PostgreSQL + página Nó) |
| RF17 | Diagnósticos: comunicação, offline, ADC, comando sem ACK | MVP | parcial: falta o motivo do reset do nó (ADC sem leitura já aparece) |
| RF18 | Leitura Modbus de CLP | F2 | não feito (RS-485 fora da placa rev A) |

## Não funcionais

| ID | Requisito | Meta | Situação |
| --- | --- | --- | --- |
| RNF01 | Latência telemetria → dashboard | ≤ 2 s | sem registro (a página Ao vivo atualiza na chegada da mensagem) |
| RNF02 | Latência comando → ACK | ≤ 3 s | sem registro |
| RNF03 | Entrega de pacotes a 100 m (interno) | ≥ 95 % | sem registro |
| RNF04 | Capacidade | 4 nós a 10 s; projetado para 16 | feito no desenho (~0,5 % de ocupação por nó) |
| RNF05 | Duty cycle por nó | ≤ 1 % | feito no cálculo: ~51 ms a cada 10 s ≈ 0,5 % |
| RNF06 | Isolamento campo / lógica | Optoacopladores, ≥ 1 kV | feito (PC817) |
| RNF07 | Proteção elétrica | Polaridade reversa, TVS, fusível | feito (1N5822, TVS P6KE33CA, PTC rearmável de 0,75 A no lugar do fusível) |
| RNF08 | Precisão analógica | ≤ 1 % do fundo de escala | parcial: falta a calibração de 2 pontos no firmware |
| RNF09 | Recuperação automática | Watchdog; volta sozinho após queda | feito (watchdog do loop; systemd e Docker reiniciam os serviços; OTA volta à imagem anterior) |
| RNF10 | Integridade e segurança | CRC; MQTT com senha; cifra em F2 | feito sem cifra: CRC no rádio, no pacote e no enlace; MQTT e painel com senha; aprovação de nós |
| RNF11 | Modularidade | Novo nó só com cadastro | mudou: novo nó só com aprovação no painel (cadastro automático como pendente) |
| RNF12 | Rádio | 915 MHz (ISM, Anatel) | feito (916,8 MHz) |

## Validação

Roteiros e resultados: [`testes/README.md`](testes/README.md).

| ID | Teste | Aprovado se | Situação |
| --- | --- | --- | --- |
| V01 | Fonte 24 V → 5 V / 3,3 V, polaridade invertida | ±5 %; sem danos | sem registro |
| V02 | Entradas digitais a 0 V e 24 V; isolação | Leitura correta; sem continuidade campo–lógica | sem registro |
| V03 | Saídas digitais com carga ou CLP | Aciona e desliga | sem registro |
| V04 | Entradas analógicas em 0, 2,5, 5, 7,5, 10 V | Erro ≤ 1 % | sem registro (falta calibração) |
| V05 | 500 pacotes a 10, 50, 100 m | Entrega ≥ 95 % a 100 m | sem registro |
| V06 | `mosquitto_sub -t 'idc/#'` | Todo pacote em JSON, sem duplicados | sem registro |
| V07 | Mudar entrada e cronometrar no dashboard | ≤ 2 s | sem registro |
| V08 | Escrever saída pelo dashboard | ACK ≤ 3 s | sem registro |
| V09 | Desligar um nó | Offline em ≤ 3 períodos; volta sozinho | sem registro |
| V10 | Cortar energia / Wi-Fi | Recupera sem intervenção | sem registro |
| V11 | 1 h de histórico | Sem lacunas fora dos períodos offline | testado com o simulador; falta com placas |
| V12 | OTA | Versão nova no `status` | feito: demonstrado na placa pela `IDC-OTA` (04/12/2026, nó 744A) e pela internet, com Wi-Fi / hotspot do celular (06/12/2026); falta guardar o vídeo em `docs/evidencias/` |
| V13 | Modbus (F2) | Valor igual ao do CLP | não feito |
