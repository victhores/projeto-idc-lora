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
| 5 | Heltec V3 como rádio do gateway, ligado ao Pi por USB | Módulo LoRa no SPI do Pi (HAT) | Mesma placa dos nós, sem driver de rádio no Linux |
| 6 | JSON por linha na serial | Binário com COBS | O Node-RED lê direto, e dá para testar e depurar no monitor serial |
| 7 | Lógica de rede no firmware do gateway; Node-RED no Pi faz serial ↔ MQTT | Ponte em Python (systemd) | Um programa a menos no Pi; a lógica já roda e foi validada na bancada |
| 8 | MQTT como contrato entre gateway e nuvem | Dashboard lendo a serial direto, sem broker | Vale 2 pontos e separa as partes da equipe |
| 9 | Docker Compose no Pi | Instalação manual de cada serviço | Sobe tudo com um comando, em versões fixas |
| 10 | InfluxDB + Grafana | MySQL / SQLite | Banco feito para séries temporais, com gráficos prontos |
| 11 | PlatformIO + Arduino + API `Radio` da Heltec | RadioHead / RadioLib / ESP-IDF puro | É a biblioteca da própria placa, e funcionou na bancada |
| 12 | CI, CODEOWNERS e template de PR | Commits direto na `main` | Git é obrigatório e o histórico prova quem fez o quê |
| 13 | Biblioteca da Heltec em vez da RadioHead | RadioHead com correções | Funcionou na bancada sem mexer no driver do rádio |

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

## 5. Heltec V3 como rádio do gateway, via USB

- **Por quê:** é a mesma placa e a mesma camada de rádio dos nós, então o que funciona no nó funciona
  no gateway. Um módulo LoRa no SPI do Pi exigiria um driver Linux para o SX1262 e fiação extra.
- **Bônus:** o Pi pode ser trocado por um notebook para testes, porque basta uma porta USB.

## 6. JSON por linha na serial

- **Por quê:** o Node-RED lê linhas JSON direto (nó `serial in` + `json`), e qualquer um vê o tráfego
  no monitor serial. Linhas com `#` são depuração e são ignoradas.
- **Alternativa:** binário com COBS. Economiza bytes, mas a serial USB a 115200 tem folga de sobra e
  exigiria um decodificador no Pi.

## 7. Lógica de rede no gateway, Node-RED no Pi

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

Mosquitto, Node-RED, InfluxDB e Grafana sobem com `docker compose up -d`.

- **Por quê:** qualquer membro reproduz o ambiente no próprio PC para testar, e o Pi pode ser
  reinstalado em minutos. As versões das imagens são fixas, então "funciona na minha máquina" vale para todos.
- **Senhas fora do git:** `.env` e `passwd` estão no `.gitignore`; o repositório tem só `.env.example`.
- **Broker sem acesso anônimo:** atende o RNF10 (segurança) com pouco esforço.

## 10. InfluxDB + Grafana para o histórico

- **Por quê:** os dados são séries temporais (valor + horário). O InfluxDB é feito para isso:
  grava rápido, apaga dados antigos sozinho (retenção de 30 dias configurada) e consulta por intervalo
  de tempo. O Grafana já traz gráficos de tendência prontos, o que garante o ponto extra com pouco código.
- **Alternativas:** MySQL ou PostgreSQL exigiriam modelar tabelas e montar os gráficos à mão. SQLite
  funciona, mas sem retenção automática nem visualização.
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

## Pendências conhecidas

| Item | Situação | Responsável |
| --- | --- | --- |
| Node-RED lendo a serial do Heltec e publicando no MQTT | Não implementado; precisa mapear a serial no contêiner do Node-RED | Fábio e Bruno |
| Calibração das AI (`AI_FATOR` em `pinos.h`) | Fator teórico 3,2; calibrar com 10,000 V no borne | Victor |
| Monitor do 24 V (AIN2) | Não lido | Victor |
| Diagnóstico (RF17) | Gateway já conta perdidos e `cmd_falhou`; falta erro de ADC e motivo do reset no JSON | Victor |
| OTA (bônus) | Para depois | Victor |
| Flows do Node-RED | Arquivo vazio | Bruno |
| Gravação no InfluxDB e dashboards do Grafana | Não implementado | Lucas |
