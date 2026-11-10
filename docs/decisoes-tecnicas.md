# Decisões técnicas

Por que cada parte do repositório foi feita do jeito que está. Cada decisão traz o motivo, as
alternativas descartadas e quando vale rever. Use este arquivo para preparar a arguição: o
professor costuma perguntar "por que não X?".

## Resumo

| # | Decisão | Alternativa descartada | Motivo principal |
| --- | --- | --- | --- |
| 1 | Monorepo | Um repositório por parte | Um só lugar para versionar contratos e mostrar a contribuição de todos |
| 2 | LoRa ponto a ponto com protocolo próprio | LoRaWAN / The Things Network | Precisamos de comandos rápidos do gateway para o nó; LoRaWAN classe A não entrega isso |
| 3 | Pacote binário compacto | JSON pelo rádio | Cada byte custa tempo no ar; em JSON o pacote ficaria mais de 4 vezes maior |
| 4 | Biblioteca do protocolo sem Arduino, espelhada em Python (substituída pela RadioHead, ver 13) | Código do protocolo dentro de cada firmware | Testável no PC e garante que nó e gateway falam o mesmo formato |
| 5 | LoRa32 como rádio do gateway, ligado ao Pi por USB | Módulo LoRa no SPI do Pi (HAT) | Mesma placa dos nós, sem driver de rádio no Linux |
| 6 | Enquadramento COBS na serial | Texto por linha ou SLIP | Binário seguro com 1 byte de custo e ressincronização simples |
| 7 | Ponte em Python (systemd) | Lógica dentro do Node-RED | Lógica de rede testável; Node-RED fica só com interface |
| 8 | MQTT como contrato entre gateway e nuvem | Node-RED lendo a serial direto | Vale 2 pontos e separa as partes da equipe |
| 9 | Docker Compose no Pi | Instalação manual de cada serviço | Sobe tudo com um comando, em versões fixas |
| 10 | PostgreSQL, lido pelo FlowFuse Dashboard | InfluxDB / FlowFuse Tables / SQLite / Grafana | Cadastro e leituras relacionados, SQL, uma única interface |
| 11 | PlatformIO + Arduino + RadioLib | ESP-IDF puro / biblioteca LoRa da Sandeep | Curva de aprendizado menor; RadioLib suporta o SX1262 do Heltec V3 |
| 12 | CI, CODEOWNERS e template de PR | Commits direto na `main` | Git é obrigatório e o histórico prova quem fez o quê |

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

Cabeçalho fixo de 8 bytes + payload + CRC de 2 bytes. Uma telemetria inteira tem 20 bytes.

- **Por quê:** a SF7 / 125 kHz transmite cerca de 5 kbit/s. A mesma telemetria em JSON teria cerca
  de 90 bytes, ou seja, mais de 4 vezes o tempo no ar, mais colisões e mais ocupação do canal. O gateway
  converte para JSON antes de publicar no MQTT, onde tamanho não importa.
- **Campos e motivos:**
  - `net_id`: outros grupos da turma podem usar 915 MHz no mesmo laboratório. Pacotes de outra rede são descartados.
  - versão em 4 bits: permite mudar o formato depois sem confundir firmwares antigos.
  - `seq`: serve para casar ACK com mensagem e para descartar pacotes repetidos (retransmissões).
  - `flags`: pedir ACK, marcar retransmissão e marcar cifra (fase 2) sem mudar o cabeçalho.
- **CRC-16 próprio:** o rádio já tem CRC no ar, mas o nosso cobre o caminho inteiro, inclusive a
  serial até o Pi. Usamos o CRC-16/CCITT-FALSE porque é padrão, fácil de conferir (o resultado para
  "123456789" é 0x29B1) e existe em qualquer linguagem.
- **Little-endian:** é a ordem nativa do ESP32 e do Raspberry Pi, então ninguém precisa inverter bytes.

## 4. Biblioteca do protocolo compartilhada e espelhada

`firmware/lib/lora_protocol` (C++) é usada pelo nó e pelo rádio do gateway. O
`gateway/lora-bridge/.../protocol.py` é a versão em Python.

- **Sem dependência do Arduino:** a biblioteca só usa C/C++ padrão. Assim ela roda no PC, e os
  testes (`pio test -e native`) rodam sem placa nenhuma, inclusive no CI.
- **Mesmo vetor de teste nos dois lados:** os testes em C++ e em Python montam a mesma telemetria e
  conferem os mesmos 20 bytes. Se alguém mudar um lado e esquecer o outro, o CI quebra.
- **Instalada por `symlink://`** no `platformio.ini`: os dois firmwares usam a mesma pasta, sem copiar código.

## 5. LoRa32 como rádio do gateway, via USB

O Pi não fala LoRa diretamente. Um Heltec V3 ligado na USB faz a ponte.

- **Por quê:** é a mesma placa e o mesmo código de rádio dos nós, então o que funciona no nó funciona
  no gateway. Ligar um módulo LoRa no SPI do Pi exigiria um driver Linux para o SX1262 e fiação extra.
- **Firmware burro de propósito:** o rádio do gateway só repassa pacotes. Toda a lógica fica no Pi, onde
  é mais fácil depurar, registrar logs e atualizar sem gravar firmware.
- **Bônus:** o Pi pode ser trocado por um notebook para testes, porque basta uma porta USB.

## 6. Enquadramento COBS na serial

Cada pacote na serial é codificado em COBS e terminado com o byte 0x00.

- **Problema:** o pacote é binário e pode conter qualquer byte. Precisamos saber onde cada pacote começa e termina.
- **Por que COBS:** remove todos os 0x00 do conteúdo, então 0x00 vira um separador seguro. O custo é de
  no máximo 1 byte a cada 254. Se um byte se perder, o próximo 0x00 já ressincroniza.
- **Alternativas:** texto em hexadecimal por linha (dobra o tamanho), SLIP (mais regras de escape) ou
  prefixo de tamanho (um byte perdido desalinha tudo).
- **RSSI e SNR vão na frente do pacote** para o Pi saber a qualidade do sinal de cada mensagem (RF13).

## 7. Ponte em Python como serviço systemd

O `lora-bridge` lê a serial, valida, descarta duplicados, detecta nós offline e publica no MQTT.

- **Por que não no Node-RED:** dá para ler a serial no Node-RED, mas a lógica de rede (duplicados,
  offline, fila de comandos com retransmissão) fica difícil de testar em flows. Em Python ela tem testes
  automáticos (`pytest`), e o Node-RED fica só com a interface.
- **Por que fora do Docker:** acesso à porta serial USB a partir de um contêiner é chato (permissões,
  mudança de `/dev/ttyUSB*`). Rodando como serviço systemd com `Restart=always`, ele volta sozinho após
  uma queda (RNF09).
- **Reconexão:** se a serial cair, ele tenta de novo a cada 5 s em vez de encerrar.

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
  pelo mesmo motivo da decisão 7: lógica testável com `pytest`, e a interface só lê do banco.
- **Alternativas:**
  - InfluxDB: feito para séries temporais, mas sem relacionamentos e com linguagem própria (Flux).
  - FlowFuse Tables (PostgreSQL gerenciado do Node-RED): não tem plano gratuito, depende de internet
    (afeta o V10) e mudaria o setup do Node-RED. Como também é PostgreSQL, dá para migrar o mesmo schema.
  - SQLite: sem acesso simultâneo pela rede (Node-RED e db-writer em processos diferentes).
  - Grafana para os gráficos: bom para análise, mas seria uma segunda interface para operar e apresentar.
- **Rever se:** o volume crescer muito. A extensão TimescaleDB acrescenta retenção automática e
  agregação por hora sem mudar as tabelas.
- **Pi 4 de 8 GB** aguenta tudo isso com folga.

## 11. Firmware: PlatformIO, Arduino e RadioLib

- **Arduino em vez de ESP-IDF puro:** a equipe já conhece, há bibliotecas prontas para ADS1115, MCP4725 e
  OLED, e o FreeRTOS continua disponível por baixo quando precisarmos de tarefas.
- **RadioLib:** suporta o SX1262 do Heltec V3. A biblioteca `LoRa` (sandeepmistry), muito usada em
  tutoriais, só funciona com o SX1276/78 das placas antigas.
- **Versões fixas** (`espressif32@6.9.0`, `RadioLib@7.1.2`): uma atualização automática não quebra o
  build na véspera da apresentação.
- **Ambiente `native`:** compila os testes do protocolo no PC.
- **Comportamento do nó já implementado:**
  - Telemetria a cada 10 s com **variação aleatória de ±20 %**, para que dois nós ligados juntos não fiquem
    transmitindo sempre ao mesmo tempo e colidindo.
  - Telemetria **sem ACK**: se uma se perder, a próxima chega em 10 s. ACK fica para comandos e eventos,
    onde perder a mensagem importa.
  - LED pisca rápido se o rádio não iniciar, um diagnóstico visível sem precisar de um PC.
- **Offline após 3 períodos sem mensagem (no gateway):** um pacote perdido isolado não gera alarme falso.

## 12. CI, CODEOWNERS e template de PR

- **CI (GitHub Actions):** a cada push e PR compila os dois firmwares e roda os testes do protocolo e do
  gateway. Quebrar o build de outro membro aparece antes do merge.
- **CODEOWNERS:** cada pasta tem um dono que é chamado automaticamente para revisar.
- **Template de PR:** pede "como foi testado" e "evidências", que vão direto para a apresentação.

## 13. Troca para a RadioHead (23/10/2026)

O nó passou a usar a biblioteca **RadioHead** (`RH_SX126x` + `RHReliableDatagram`), na lib nova
`firmware/lib/lora_link`. A implementação própria (`lora_protocol` + RadioLib) continua no repositório
como plano B (`pio run -e heltec_v3_radiolib`).

- **Por quê:** é mais fácil de justificar no relatório usar uma biblioteca consolidada do que manter
  endereçamento, ACK e retransmissão escritos à mão. A RadioHead é usada há mais de 10 anos e entrega
  isso pronto em `sendtoWait()` / `recvfromAck()`.
- **O que a RadioHead faz:** cabeçalho de 4 bytes (destino, origem, id, flags), ACK automático,
  retransmissão com timeout, descarte de repetidas. O CRC fica com o próprio rádio.
- **O que continua nosso:** só o conteúdo. O primeiro byte do payload é o tipo da mensagem e o resto segue
  a tabela "Tipos" de `docs/protocolo-lora.md`.
- **Risco:** o driver `RH_SX126x` da RadioHead foi testado pelo autor em módulos NiceRF, Ra-01SC e
  CubeCell, mas **não no ESP32-S3 nem no Heltec V3**, e há relato de falha de inicialização nessa placa
  no fórum da Heltec. Por isso há o teste de bancada `ping_a` / `ping_b`. Se ele falhar, voltamos para a
  versão RadioLib sem perder nada.
- **Gateway migrado junto:** o rádio do gateway também usa a `lora_link` (endereço 0x00) e repassa ao Pi
  quadros `[RSSI][origem][destino][id][tipo][corpo]`. A ponte em Python lê esse formato em
  `serial_link.py`. O formato próprio antigo continua nos ambientes `heltec_v3_radiolib`.
- **Telemetria também usa `sendtoWait`, sem retransmissão:** o filtro de duplicados da RadioHead compara o
  id da mensagem, e só o `sendtoWait` gera um id novo a cada envio. Com `sendto` puro, telemetrias
  seguidas teriam o mesmo id e seriam descartadas como repetidas.

## Pendências conhecidas

| Item | Situação | Responsável |
| --- | --- | --- |
| Pinos de DI, DO e I²C em `board_pins.h` | Provisórios até o esquemático fechar | Victor |
| Tensão do TCXO do Heltec V3 (1,8 V) | Conferir na placa; se o rádio não iniciar, testar 1,6 V | Victor |
| JOIN / JOIN_ACCEPT e endereço salvo na NVS | Não implementado; endereço fixo 0x01 | Victor e Fábio |
| Teste de bancada da RadioHead no Heltec V3 (`ping_a` / `ping_b`) | A fazer; decide se seguimos com a RadioHead | Victor |
| Tópicos `cmd` e `cmd/ack` no lora-bridge (RF10) | Envio pronto (`send_to_node`); falta ligar ao MQTT | Fábio |
| Leitura do mapa de hardware de cada nó | Fixo em 4 DI / 2 DO até o JOIN existir | Fábio |
| Telas finais do dashboard | Exemplo com 3 páginas lendo o banco em `cloud/node-red/flows.json` ([guia](guia-dashboard.md)) | Bruno |
| Telas de histórico no FlowFuse Dashboard | Exemplo em `cloud/node-red/exemplos/`; telas finais a fazer | Bruno, com consultas do Lucas |
