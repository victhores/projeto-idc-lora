# Decisões técnicas

Por que cada parte do repositório foi feita do jeito que está. Cada decisão traz o motivo, as
alternativas descartadas e quando vale rever. Use este arquivo para preparar a arguição: o
professor costuma perguntar "por que não X?".

## Resumo

| # | Decisão | Alternativa descartada | Motivo principal |
| --- | --- | --- | --- |
| 1 | Monorepo | Um repositório por parte | Um só lugar para versionar contratos e mostrar a contribuição de todos |
| 2 | LoRa ponto a ponto com protocolo próprio | LoRaWAN / The Things Network | Precisamos de comandos rápidos do gateway para o nó; LoRaWAN classe A não entrega isso |
| 3 | Pacote binário compacto (STATUS de 16 bytes) | JSON pelo rádio | Cada byte custa tempo no ar; em JSON o pacote ficaria mais de 4 vezes maior |
| 4 | Um só projeto PlatformIO para nó e gateway, com `lib/protocolo` comum | Projetos separados com o protocolo copiado | Nó e gateway compilam o mesmo `protocolo.h`, então não há como discordarem |
| 5 | Heltec V3 como rádio do gateway, ligado ao Pi por UART (USB na bancada) | Módulo LoRa no SPI do Pi (HAT) | Mesma placa dos nós, sem driver de rádio no Linux |
| 6 | Linhas de texto com CRC (`$TIPO,...*CRC`) entre modem e Pi | JSON sem CRC / binário com COBS | Legível no monitor serial, e byte corrompido nunca vira dado |
| 7 | ~~Lógica de rede no firmware do gateway~~ → substituída pela 14 | | |
| 8 | MQTT como contrato entre gateway e nuvem | Dashboard lendo a serial direto, sem broker | Vale 2 pontos e separa as partes da equipe |
| 9 | Docker Compose no Pi | Instalação manual de cada serviço | Sobe tudo com um comando, em versões fixas |
| 10 | PostgreSQL, lido pelo FlowFuse Dashboard | InfluxDB / FlowFuse Tables / SQLite / Grafana | Cadastro e leituras relacionados, SQL, uma única interface |
| 11 | PlatformIO + Arduino + API `Radio` da Heltec | RadioHead / RadioLib / ESP-IDF puro | É a biblioteca da própria placa, e funcionou na bancada |
| 12 | CI, CODEOWNERS e template de PR | Commits direto na `main` | Git é obrigatório e o histórico prova quem fez o quê |
| 13 | Biblioteca da Heltec em vez da RadioHead | RadioHead com correções | Funcionou na bancada sem mexer no driver do rádio |
| 14 | Gateway = modem LoRa transparente; serviço `lora-ponte` no Pi faz a rede e o MQTT; Node-RED só MQTT | Lógica no firmware do gateway + Node-RED lendo a serial | O gateway não precisa saber de DI/DO/AI; lógica testável no PC; enlace vigiado com alarme |

## 1. Monorepo

Um único repositório com `firmware/`, `gateway/`, `cloud/`, `hardware/` e `docs/`.

- **Por quê:** os contratos entre as partes (formato do pacote, tópicos MQTT, pinagem) mudam juntos.
  Num só repositório, uma mudança no protocolo altera nó e gateway no mesmo pull request.
- **Bônus para a nota:** "versionamento de código no git" é obrigatório, e a apresentação precisa
  mostrar a contribuição de cada membro. Um único histórico de commits e PRs serve de evidência.
- **Alternativa:** um repositório por parte. Descartada porque obriga a sincronizar versões entre
  repositórios, e a equipe é pequena.

## 2. LoRa ponto a ponto, sem LoRaWAN

Os nós falam LoRa "cru" com o rádio do gateway, usando um protocolo nosso.

- **Por quê:** no LoRaWAN classe A, o nó só escuta logo depois de transmitir. Um comando vindo do
  dashboard ficaria esperando até a próxima telemetria (até 10 s). Como nossos nós são alimentados
  em 24 V e não precisam economizar bateria, eles podem ficar sempre escutando, e o comando chega na hora.
- **Outros motivos:** LoRaWAN exige um gateway de 8 canais (SX1302, caro) ou um servidor de rede
  (ChirpStack/TTN), o que é infraestrutura demais para 4 nós. O próprio escopo pede um "protocolo
  próprio", o que também é material para a arguição.
- **Custo da escolha:** nós mesmos implementamos endereçamento, ACK, retransmissão e duplicados.
- **Rever se:** o projeto precisar de dezenas de nós a bateria.

## 3. Pacote binário

Cabeçalho de 6 bytes + corpo + CRC de 2 bytes. Um STATUS inteiro tem 16 bytes. Detalhes em
`docs/protocolo-lora.md`.

- **Por quê:** a SF7 / 125 kHz transmite cerca de 5 kbit/s. O mesmo STATUS em JSON teria cerca
  de 90 bytes, ou seja, mais de 4 vezes o tempo no ar, mais colisões e mais ocupação do canal. O
  gateway converte para JSON antes de mandar ao Pi, onde tamanho não importa.
- **Campos e motivos:**
  - `netId`: outros grupos da turma podem usar 915 MHz no mesmo laboratório. Pacotes de outra rede são descartados.
  - `versao`: permite mudar o formato depois sem confundir firmwares antigos.
  - `nodeId` vindo do MAC: cada placa tem um ID único sem configurar nada (RF05).
  - `seq`: serve para descartar repetidos, contar perdidos e casar o ACK com o STATUS.
- **CRC-16 próprio:** o rádio já confere um CRC no ar; o nosso pega pacote montado errado (struct de
  outra versão, bug ao preencher). CRC-16/CCITT-FALSE: padrão e fácil de conferir ("123456789" → 0x29B1).
- **Little-endian:** ordem nativa do ESP32, nos dois lados.

## 4. Um só projeto para nó e gateway

`firmware/no-gateway` tem os ambientes `node` e `gateway`, e as bibliotecas próprias ficam em `lib/`
(`protocolo`, `ads1115`, `tela`).

- **Por quê:** o formato do pacote, os tempos (heartbeat, offline) e os parâmetros de rádio ficam num
  lugar só. Mudar o protocolo muda os dois firmwares no mesmo commit.
- **Alternativa:** uma biblioteca de protocolo espelhada em Python. Ficou desnecessária quando a
  lógica de rede foi para o firmware do gateway (decisão 7).

## 5. Heltec V3 como rádio do gateway, via UART (USB na bancada)

- **Por quê:** é a mesma placa e a mesma camada de rádio dos nós, então o que funciona no nó funciona
  no gateway. Um módulo LoRa no SPI do Pi exigiria um driver Linux para o SX1262 e fiação extra.
- **Bônus:** o Pi pode ser trocado por um notebook para testes, porque o modem também fala pela USB.
- **Na versão final** o modem fica na caixa do Pi, ligado por fios fixos na UART (GPIO14/15), sem o
  conector USB, que é o ponto fraco mecânico. Ver a decisão 14.

## 6. Linhas de texto com CRC entre modem e Pi (11/11/2026)

Antes era JSON por linha (gateway legado). Agora cada linha é `$TIPO,campos*CRC`
([`enlace-modem-pi.md`](enlace-modem-pi.md)).

- **Por quê:** continua legível no monitor serial, mas cada linha tem CRC-16. Um mau contato pode
  corromper bytes; com o CRC a linha é descartada e contada, nunca vira um valor errado no dashboard.
  As mensagens do bootloader do ESP32 também são ignoradas (não começam com `$`).
- **Alternativa:** binário com COBS. Economiza bytes, mas a 115200 baud há folga de sobra e o binário
  não dá para ler nem digitar no monitor serial.

## 7. Lógica de rede no gateway, Node-RED no Pi (substituída pela decisão 14)

O Heltec do gateway valida, descarta duplicados, conta perdidos, detecta offline, confirma mudanças de
DI e cuida da fila de comandos (3 tentativas, RF10). Cada mensagem vira uma linha JSON com o `node`
de origem. O Node-RED, rodando no próprio Pi, publica cada linha no tópico MQTT daquele nó e manda os
comandos de volta pela serial.

- **Por quê:** essa lógica já roda e foi validada na bancada. Fica um programa a menos para instalar e
  manter no Pi.
- **Custo:** a lógica de rede não tem testes automáticos no PC; a validação é na bancada.
- **Alternativa:** ponte em Python como serviço systemd. Descartada.

## 8. MQTT como contrato central

Tudo que a interface sabe vem de tópicos `idc/<gateway>/node/<id>/...`.

- **Por quê:** a etapa de nuvem com MQTT vale 2 pontos. Além disso, o MQTT separa o trabalho: o Fábio
  publica e o Bruno consome, e cada um testa sozinho (`mosquitto_pub` / `mosquitto_sub`).
- **Detalhes:**
  - Tópicos hierárquicos permitem assinar um nó (`idc/gw1/node/03/#`) ou tudo (`idc/#`).
  - `status` é **retido**: quem abrir o dashboard vê na hora se o nó está online, sem esperar a próxima mensagem.
  - **LWT** (testamento): se o gateway cair, o broker publica `gateway/status` offline sozinho.
  - QoS 1 garante a entrega pelo menos uma vez sem o custo do QoS 2.
- **Nuvem:** o Mosquitto do Pi pode fazer bridge para um broker gratuito. Basta descomentar o trecho no `mosquitto.conf`.

## 9. Docker Compose no Pi

Mosquitto, Node-RED, PostgreSQL e db-writer sobem com `docker compose up -d`.

- **Por quê:** qualquer membro reproduz o ambiente no próprio PC para testar, e o Pi pode ser
  reinstalado em minutos. As versões das imagens são fixas, então "funciona na minha máquina" vale para todos.
- **Senhas fora do git:** `.env` e `passwd` estão no `.gitignore`; o repositório tem só `.env.example`.
- **Broker sem acesso anônimo:** atende o RNF10 (segurança) com pouco esforço.

## 10. PostgreSQL para o histórico, exibido no FlowFuse Dashboard (revisada em 10/11/2026)

A estrutura inicial previa InfluxDB. Trocamos por PostgreSQL antes de gravar qualquer dado.
Modelo e consultas em [`banco-de-dados.md`](banco-de-dados.md).

- **Por quê:** o cadastro (nós, depois canais) e as leituras se relacionam. No PostgreSQL isso vira
  tabelas com chave primária e estrangeira, e as consultas são em SQL, que a equipe e a banca conhecem.
  O volume é pequeno (4 nós a 10 s ≈ 35 mil linhas por dia), então um banco relacional comum dá conta.
- **Interface:** o histórico é exibido no próprio Node-RED com o FlowFuse Dashboard 2.0
  (`@flowfuse/node-red-dashboard`, gratuito, Apache-2.0), que consulta o banco com
  `node-red-contrib-postgresql`. Uma tela só para o estado ao vivo e a tendência (RF16), em vez de
  Node-RED + Grafana. O banco entrega views prontas para cada tela (`v_estado_no`, `v_leitura`).
- **Gravação:** serviço `db-writer` (Python, no Docker) assina o MQTT e grava. Fica fora do Node-RED
  pelo mesmo motivo da decisão 14: lógica testável com `pytest`, e a interface só lê do banco.
- **Alternativas:**
  - InfluxDB: feito para séries temporais, mas sem relacionamentos e com linguagem própria (Flux).
  - FlowFuse Tables (PostgreSQL gerenciado do Node-RED): não tem plano gratuito, depende de internet
    (afeta o V10) e mudaria o setup do Node-RED. Como também é PostgreSQL, dá para migrar o mesmo schema.
  - SQLite: sem acesso simultâneo pela rede (Node-RED e db-writer em processos diferentes).
  - Grafana para os gráficos: bom para análise, mas seria uma segunda interface para operar e apresentar.
- **Rever se:** o volume crescer muito. A extensão TimescaleDB acrescenta retenção automática e
  agregação por hora sem mudar as tabelas.
- **Pi 4 de 8 GB** aguenta tudo isso com folga.

## 11. Firmware: PlatformIO, Arduino e a biblioteca da Heltec

- **Arduino em vez de ESP-IDF puro:** a equipe já conhece e há bibliotecas prontas.
- **API `Radio` da Heltec** (`heltecautomation/Heltec ESP32 Dev-Boards`): é a da própria placa, com o
  SX1262 do V3 já configurado. Ver a decisão 13.
- **Versões fixas** (`espressif32@8.0.0`): uma atualização automática não quebra o build na véspera.
- **Comportamento do nó:**
  - STATUS a cada **10 s ±1 s** aleatório, para dois nós ligados juntos não ficarem colidindo.
  - STATUS por exceção: mudança de DI na hora e variação de AI ≥ 2 % do fundo de escala.
  - **Mudança de DI é repetida até o ACK do gateway**, com espera que dobra (1, 2, 4, 8, 10 s) para não
    ocupar o canal se o gateway estiver desligado. STATUS periódico não pede ACK: o próximo chega em 10 s.
  - AI em mV do campo (0–10 000): o nó já aplica o fator 3,2 do divisor da PCB.
  - **Watchdog do loop** (`enableLoopWDT`): se o `loop()` travar por ~5 s, a placa reinicia (RNF09).
- **Offline após 3 períodos sem mensagem (no gateway):** um pacote perdido isolado não gera alarme falso.

## 12. CI, CODEOWNERS e template de PR

- **CI (GitHub Actions):** a cada push e PR compila o firmware do nó e o do gateway. Quebrar o build de outro membro aparece antes do merge.
- **CODEOWNERS:** cada pasta tem um dono que é chamado automaticamente para revisar.
- **Template de PR:** pede "como foi testado" e "evidências", que vão direto para a apresentação.

## 13. Troca da RadioHead pela biblioteca da Heltec (10/11/2026)

Em 23/10 o plano passou a usar a RadioHead (`RH_SX126x` + `RHReliableDatagram`). Ela só funcionou no
Heltec V3 depois de três correções (espera do BUSY, DIO1 tratado fora da interrupção e TCXO). Em paralelo,
o firmware feito com a API `Radio` da própria Heltec funcionou na bancada com nó e gateway, e virou o
código principal.

- **O que se ganhou:** nenhuma correção no driver do rádio; um protocolo pequeno e todo nosso, fácil de
  explicar na arguição.
- **O que fizemos à mão:** ACK (só para mudança de DI e comandos), repetição e descarte de duplicados.
- **O código antigo** (`firmware/node`, `firmware/gateway-radio`, `lora_link`, `lora_protocol`) e a ponte
  em Python foram apagados; ficam no histórico do git.

## 14. Gateway como modem LoRa e serviço lora-ponte no Pi (11/11/2026)

O Victor quer que "os nós conversem com o Node-RED" e que o gateway sirva só para dar alcance (o Pi não
tem rádio LoRa). Ficou assim:

- **Heltec do gateway = modem:** repassa todo quadro com `NET_ID` e CRC certos, com RSSI/SNR, e
  transmite o que o Pi mandar. Não conhece DI, DO, AI nem a tabela de nós.
- **`lora-ponte` (Python, systemd) no Pi = "servidor de rede":** decodifica, ACK, duplicados,
  offline, fila de comandos, MQTT por nó.
- **Node-RED só MQTT.**

- **Por quê:** é o desenho do LoRaWAN (gateway que repassa + servidor de rede). Um nó com sensor novo
  muda só o `lora-ponte`, nunca o firmware do gateway. A lógica de rede ganhou testes automáticos no PC
  e um simulador para desenvolver sem placas. O Node-RED deixa de depender de nó de serial e de mapear
  a porta no contêiner.
- **Meio físico:** UART pelos pinos (GPIO14/15 do Pi ↔ 48/47 do Heltec), com Heltec e Pi na mesma caixa.
  A USB continua funcionando para bancada, e o Wi-Fi (UDP) existe como plano B e canal redundante
  (ambiente `gateway_wifi`). O modem fala por todos os canais ao mesmo tempo.
- **Mau contato:** heartbeat de 1 s nos dois sentidos; sem ele por 3,5 s o Pi publica o alarme
  `gateway/enlace` (`ok: false`), reabre a porta sozinho e, se houver outro canal, passa a usá-lo.
  Opcional: reset do modem pelo GPIO17.
- **Custo:** o ACK da DI passa a ser gerado no Pi (alguns milissegundos a mais, longe do 1 s de espera
  do nó) e há um programa a mais no Pi (instalado por `instalar.sh`).
- **Alternativas descartadas:** MQTT direto no Heltec por Wi-Fi (o gateway teria de ficar perto do
  roteador e a lógica continuaria presa ao firmware); Node-RED lendo a serial (lógica sem testes e
  frágil a mau contato); HAT LoRa no SPI (hardware extra).

## Pendências conhecidas

| Item | Situação | Responsável |
| --- | --- | --- |
| Validar modem + `lora-ponte` na bancada (UART, ACK da DI, offline, comandos, alarme de enlace) | Código e testes no PC prontos (PR #9); falta bancada | Victor / Fábio |
| Calibração das AI (`AI_FATOR` em `pinos.h`) | Fator teórico 3,2; calibrar com 10,000 V no borne | Victor |
| Monitor do 24 V (AIN2) | Não lido | Victor |
| Diagnóstico (RF17) | `lora-ponte` publica perdidos, duplicados, `cmd/ack falhou` e saúde do enlace; falta erro de ADC e motivo do reset do nó | Victor |
| OTA (bônus) | Implementada: ordem por LoRa, download por Wi-Fi do Pi ([`ota.md`](ota.md)); falta validar na bancada (V12) | Victor |
| Telas finais do dashboard | Exemplo com 3 páginas lendo o banco em `cloud/node-red/flows.json` ([guia](guia-dashboard.md)) | Bruno |
| Banco com dados reais do `lora-ponte` (teste V11, 1 h) | Testado com o simulador do `lora-ponte`; falta bancada | Lucas |
