# Requisitos

Versão 2 (22/10/2026), aprovada pela equipe. **MVP** garante a nota base; **F2** entra se sobrar tempo.

## Critérios do professor

| Critério | Pontos |
| --- | --- |
| Projeto e confecção da PCI | 3 |
| Apresentação e arguição individual (com a contribuição de cada membro) | 3 |
| Validação da etapa de nuvem com MQTT | 2 |
| Validação de circuito | 1 |
| Documentação | 1 |
| Desafios: OTA, banco de dados, encapsulamento impresso | +1 cada |

Obrigatórios (sem eles o projeto conta como não entregue): levantamento de requisitos, git,
Node-RED, LoRa, documentação da PCI, apresentação com evidências de funcionamento.

## Funcionais

| ID | Requisito | Prioridade |
| --- | --- | --- |
| RF01 | 4 entradas digitais 24 Vcc isoladas por nó | MVP |
| RF02 | 2 saídas digitais 24 Vcc por nó | MVP |
| RF03 | 2 entradas analógicas 0–10 V via ADC externo (ADS1115) | MVP |
| RF04 | 1 saída analógica 0–10 V via DAC (MCP4725 + amp-op) | F2 |
| RF05 | ID único por nó (MAC) e anúncio ao gateway ao ligar | MVP |
| RF06 | Telemetria periódica (10 s, configurável) e por evento de entrada digital | MVP |
| RF07 | Execução de comandos com ACK | MVP |
| RF08 | Gateway valida, remove duplicados e publica em MQTT | MVP |
| RF09 | Nó offline após 3 períodos sem mensagem | MVP |
| RF10 | Fila de comandos com até 3 retransmissões | MVP |
| RF11 | Painel por nó no Node-RED, gerado pelo cadastro | MVP |
| RF12 | Nome, descrição e unidade das tags editáveis sem firmware | MVP |
| RF13 | Estado de conexão, RSSI/SNR e último contato por nó | MVP |
| RF14 | Escrita de saídas pelo dashboard com confirmação | MVP |
| RF15 | Parâmetros do nó alteráveis pela interface | F2 |
| RF16 | Histórico em banco de dados com gráfico de tendência | MVP (bônus) |
| RF17 | Diagnósticos: comunicação, offline, ADC, comando sem ACK | MVP |
| RF18 | Leitura Modbus de CLP | F2 |

## Não funcionais

| ID | Requisito | Meta |
| --- | --- | --- |
| RNF01 | Latência telemetria → dashboard | ≤ 2 s |
| RNF02 | Latência comando → ACK | ≤ 3 s |
| RNF03 | Entrega de pacotes a 100 m (interno) | ≥ 95 % |
| RNF04 | Capacidade | 4 nós a 10 s; projetado para 16 |
| RNF05 | Duty cycle por nó | ≤ 1 % |
| RNF06 | Isolamento campo / lógica | Optoacopladores, ≥ 1 kV |
| RNF07 | Proteção elétrica | Polaridade reversa, TVS, fusível |
| RNF08 | Precisão analógica | ≤ 1 % do fundo de escala |
| RNF09 | Recuperação automática | Watchdog; volta sozinho após queda |
| RNF10 | Integridade e segurança | CRC; MQTT com senha; cifra em F2 |
| RNF11 | Modularidade | Novo nó só com cadastro |
| RNF12 | Rádio | 915 MHz (ISM, Anatel) |

## Validação

| ID | Teste | Aprovado se |
| --- | --- | --- |
| V01 | Fonte 24 V → 5 V / 3,3 V, polaridade invertida | ±5 %; sem danos |
| V02 | Entradas digitais a 0 V e 24 V; isolação | Leitura correta; sem continuidade campo–lógica |
| V03 | Saídas digitais com carga ou CLP | Aciona e desliga |
| V04 | Entradas analógicas em 0, 2,5, 5, 7,5, 10 V | Erro ≤ 1 % |
| V05 | 500 pacotes a 10, 50, 100 m | Entrega ≥ 95 % a 100 m |
| V06 | `mosquitto_sub -t 'idc/#'` | Todo pacote em JSON, sem duplicados |
| V07 | Mudar entrada e cronometrar no dashboard | ≤ 2 s |
| V08 | Escrever saída pelo dashboard | ACK ≤ 3 s |
| V09 | Desligar um nó | Offline em ≤ 3 períodos; volta sozinho |
| V10 | Cortar energia / Wi-Fi | Recupera sem intervenção |
| V11 | 1 h de histórico | Sem lacunas fora dos períodos offline |
| V12 | OTA | Versão nova no `status` |
| V13 | Modbus (F2) | Valor igual ao do CLP |
