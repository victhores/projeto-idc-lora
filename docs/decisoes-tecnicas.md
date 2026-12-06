# Decisões técnicas

Por que cada parte do repositório foi feita do jeito que está. Cada decisão traz o motivo, as
alternativas descartadas e quando vale rever. Use este arquivo para preparar a arguição: o
professor costuma perguntar "por que não X?". Estado em 06/12/2026.

## Resumo

| # | Decisão | Alternativa descartada | Motivo principal |
| --- | --- | --- | --- |
| 1 | Monorepo | Um repositório por parte | Um só lugar para versionar contratos e mostrar a contribuição de todos |
| 2 | LoRa ponto a ponto com protocolo próprio | LoRaWAN / The Things Network | Precisamos de comandos rápidos do gateway para o nó; LoRaWAN classe A não entrega isso |
| 3 | Pacote binário compacto (STATUS de 16 bytes) | JSON pelo rádio | Cada byte custa tempo no ar; em JSON o mesmo STATUS levaria ~3× mais tempo no ar |
| 4 | Um projeto PlatformIO para nó e modem, com `lib/protocolo` comum e espelho Python testado | Projetos separados com o protocolo copiado | Os firmwares compilam o mesmo `protocolo.h`; o Python do Pi é conferido byte a byte por um teste |
| 5 | Heltec V3 como rádio do gateway, ligado ao Pi por UART (USB na bancada) | Módulo LoRa no SPI do Pi (HAT) | Mesma placa dos nós, sem driver de rádio no Linux |
| 6 | Linhas de texto com CRC (`$TIPO,...*CRC`) entre modem e Pi | JSON sem CRC / binário com COBS | Legível no monitor serial, e byte corrompido nunca vira dado |
| 7 | ~~Lógica de rede no firmware do gateway~~ → substituída pela 14 | | |
| 8 | MQTT como contrato entre gateway e nuvem | Dashboard lendo a serial direto, sem broker | Vale 2 pontos e separa as partes da equipe |
| 9 | Docker Compose no Pi | Instalação manual de cada serviço | Sobe tudo com um comando, em versões fixas |
| 10 | PostgreSQL, gravado pelo db-writer e lido pelo FlowFuse Dashboard | InfluxDB / FlowFuse Tables / SQLite / Grafana | Cadastro e leituras relacionados, SQL, uma única interface |
| 11 | PlatformIO + Arduino + API `Radio` da Heltec | RadioHead / RadioLib / ESP-IDF puro | É a biblioteca da própria placa, e funcionou na bancada |
| 12 | CI, CODEOWNERS e template de PR | Commits direto na `main` | Git é obrigatório e o histórico prova quem fez o quê |
| 13 | Biblioteca da Heltec em vez da RadioHead | RadioHead com correções | Funcionou na bancada sem mexer no driver do rádio |
| 14 | Gateway = modem LoRa transparente; serviço `lora-ponte` no Pi faz a rede e o MQTT | Lógica no firmware do gateway + Node-RED lendo a serial | O gateway não precisa saber de DI/DO/AI; lógica testável no PC; enlace vigiado com alarme |
| 15 | Aprovação de nós; sem edição de cadastro no painel | Cadastro automático aberto + tela de cadastro | Nenhum nó desconhecido entra no histórico; o usuário do painel não altera dados |
| 16 | Página Ao vivo lendo o MQTT direto | Todas as telas lendo o banco | Estado na hora (RNF01) e funciona mesmo sem o db-writer |
| 17 | Acesso remoto pelo Tailscale Funnel, com senha no Node-RED | Abrir porta no roteador / Cloudflare Tunnel | HTTPS e endereço fixo sem IP público nem domínio |
| 18 | OTA: ordem pelo LoRa, imagem por Wi-Fi, SHA-256 e volta automática | Imagem pelo LoRa; a OTA do PR #11 | O arquivo de ~1 MB não cabe no canal LoRa; uma imagem ruim não pode deixar o nó parado |
| 19 | OTA pela internet (Funnel `/fw`), com reserva na rede local do Pi | Só a rede local `IDC-OTA` | A rede local prendia o Wi-Fi do Pi e derrubava o acesso remoto |
| 20 | Firmware enviado e gerenciado pelo painel, por uma rota HTTP do Node-RED | `scp` + SSH; componente de arquivo do Dashboard | Sem SSH; o componente do Dashboard para em 1 MB e o `.bin` tem ~1,06 MB |
| 21 | Pinagem escolhida na compilação (`node` / `node_protoboard`) | Dois firmwares copiados | A protoboard e a placa rev A têm pinos diferentes; um código só |
| 22 | PCB caseira de face simples com jumpers, fase 2 fora da placa; caixa impressa | Placa de 2 faces encomendada | Feita pela equipe no prazo; a caixa vale um desafio |

## 1. Monorepo

Um único repositório com `firmware/`, `gateway/`, `cloud/`, `hardware/` e `docs/`.

- **Por quê:** os contratos entre as partes (formato do pacote, tópicos MQTT, pinagem) mudam juntos.
  Num só repositório, uma mudança no protocolo altera nó e Pi no mesmo pull request.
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

Cabeçalho de 7 bytes + corpo + CRC de 2 bytes. Um STATUS inteiro tem 16 bytes. Detalhes em
[`protocolo-lora.md`](protocolo-lora.md).

- **Por quê:** a SF7 / 125 kHz, os 16 bytes levam ~51 ms no ar; o mesmo STATUS em JSON (~90 bytes)
  levaria ~159 ms, ou seja, ~3 vezes mais tempo no ar, mais colisões e mais ocupação do canal. A cada
  10 s, o binário ocupa ~0,5 % do canal por nó (meta: 1 %). Quem converte para JSON é o `lora-ponte` no
  Pi, antes de publicar no MQTT, onde tamanho não importa; o modem repassa o quadro cru em hex.
- **Campos e motivos:**
  - `netId`: outros grupos da turma podem usar 915 MHz no mesmo laboratório. Pacotes de outra rede são descartados.
  - `versao`: permite mudar o formato depois sem confundir firmwares antigos.
  - `nodeId` vindo do MAC: cada placa tem um ID único sem configurar nada (RF05).
  - `seq`: serve para descartar repetidos, contar perdidos e casar o ACK com o STATUS.
- **CRC-16 próprio:** o rádio já confere um CRC no ar; o nosso pega pacote montado errado (struct de
  outra versão, bug ao preencher). CRC-16/CCITT-FALSE: padrão e fácil de conferir ("123456789" → 0x29B1).
- **Little-endian:** ordem nativa do ESP32, nos dois lados.

## 4. Um projeto para nó e modem, com espelho Python testado

`firmware/no-gateway` tem os ambientes `node`, `node_protoboard`, `gateway`, `gateway_wifi` e
`gateway_legado`; as bibliotecas próprias ficam em `lib/` (`protocolo`, `ads1115`, `tela`, `ota`, `enlace`).

- **Por quê:** o formato do pacote, os tempos e os parâmetros de rádio ficam num lugar só. Mudar o
  protocolo muda os firmwares no mesmo commit.
- **Espelho em Python:** desde a decisão 14, quem decodifica os pacotes é o `lora-ponte`, com
  `gateway/lora-ponte/lora_ponte/protocolo.py`, uma cópia do `protocolo.h`. Para os dois nunca
  discordarem, o teste `tests/test_contrato_c.py` compila o `.h` e compara os bytes com o Python, a cada
  push no CI.

## 5. Heltec V3 como rádio do gateway, via UART (USB na bancada)

- **Por quê:** é a mesma placa e a mesma camada de rádio dos nós, então o que funciona no nó funciona
  no gateway. Um módulo LoRa no SPI do Pi exigiria um driver Linux para o SX1262 e fiação extra.
- **Bônus:** o Pi pode ser trocado por um notebook para testes, porque o modem também fala pela USB.
- **Na versão final** o modem fica na caixa do Pi, ligado por fios fixos na UART (GPIO14/15), sem o
  conector USB, que é o ponto fraco mecânico. Ver a decisão 14.

## 6. Linhas de texto com CRC entre modem e Pi (11/11/2026)

Cada linha é `$TIPO,campos*CRC` ([`enlace-modem-pi.md`](enlace-modem-pi.md)).

- **Por quê:** continua legível no monitor serial, mas cada linha tem CRC-16. Um mau contato pode
  corromper bytes; com o CRC a linha é descartada e contada, nunca vira um valor errado no dashboard.
  As mensagens do bootloader do ESP32 também são ignoradas (não começam com `$`).
- **Alternativa:** binário com COBS. Economiza bytes, mas a 115200 baud há folga de sobra e o binário
  não dá para ler nem digitar no monitor serial.

## 7. Lógica de rede no gateway (substituída em 11/11 pela decisão 14)

> Texto mantido como histórico. Hoje o firmware desta decisão é o ambiente `gateway_legado`, só para
> comparação; a ponte em Python que aqui aparece como descartada voltou como o `lora-ponte` (decisão 14).

O Heltec do gateway validava, descartava duplicados, contava perdidos, detectava offline, confirmava
mudanças de DI e cuidava da fila de comandos, e cada mensagem virava uma linha JSON lida pelo Node-RED.
Foi trocada porque essa lógica não tinha testes automáticos no PC e prendia o firmware do gateway a cada
mudança de nó.

## 8. MQTT como contrato central

Tudo que a interface sabe vem de tópicos `idc/<gateway>/node/<id>/...` ([`topicos-mqtt.md`](topicos-mqtt.md)).

- **Por quê:** a etapa de nuvem com MQTT vale 2 pontos. Além disso, o MQTT separa o trabalho: o Fábio
  publica e o Bruno consome, e cada um testa sozinho (`mosquitto_pub` / `mosquitto_sub`).
- **Detalhes:**
  - Tópicos hierárquicos permitem assinar um nó (`idc/gw1/node/744A/#`) ou tudo (`idc/#`).
  - `status` é **retido**: quem abrir o dashboard vê na hora se o nó está online, sem esperar a próxima mensagem.
  - **LWT** (testamento): se o serviço do gateway cair, o broker publica `gateway/status` offline sozinho.
  - QoS 1 garante a entrega pelo menos uma vez sem o custo do QoS 2; o banco descarta repetidos pela chave.
  - Broker sem acesso anônimo: cada serviço tem seu usuário (`bridge`, `nodered`, `dbwriter`).
- **Nuvem:** o Mosquitto do Pi pode fazer bridge para um broker gratuito. Basta descomentar o trecho no `mosquitto.conf`.

## 9. Docker Compose no Pi

Mosquitto, Node-RED, PostgreSQL e db-writer sobem com `docker compose up -d`.

- **Por quê:** qualquer membro reproduz o ambiente no próprio PC para testar, e o Pi pode ser
  reinstalado em minutos. As versões das imagens são fixas, então "funciona na minha máquina" vale para todos.
- **Senhas fora do git:** `.env` e `passwd` estão no `.gitignore`; o repositório tem só `.env.example`.
- **O `lora-ponte` fica fora do Docker**, como serviço systemd, porque precisa da UART e do GPIO do Pi.

## 10. PostgreSQL para o histórico, exibido no FlowFuse Dashboard (revisada em 10/11/2026)

A estrutura inicial previa InfluxDB. Trocamos por PostgreSQL antes de gravar qualquer dado.
Modelo e consultas em [`banco-de-dados.md`](banco-de-dados.md).

- **Por quê:** o cadastro (nós, depois canais) e as leituras se relacionam. No PostgreSQL isso vira
  tabelas com chave primária e estrangeira, e as consultas são em SQL, que a equipe e a banca conhecem.
  O volume é pequeno (4 nós a 10 s ≈ 35 mil linhas por dia), então um banco relacional comum dá conta.
- **Interface:** o histórico é exibido no próprio Node-RED com o FlowFuse Dashboard 2.0
  (`@flowfuse/node-red-dashboard`, gratuito, Apache-2.0), que consulta o banco com
  `node-red-contrib-postgresql`. O banco entrega views prontas para cada tela (`v_estado_no`, `v_leitura`).
  O estado ao vivo vem do MQTT (decisão 16).
- **Gravação:** serviço `db-writer` (Python, no Docker) assina o MQTT e grava. Fica fora do Node-RED
  pelo mesmo motivo da decisão 14: lógica testável com `pytest` (26 testes). O painel só lê o banco, e a
  única escrita dele é aprovar ou rejeitar nós (decisão 15).
- **Alternativas:**
  - InfluxDB: feito para séries temporais, mas sem relacionamentos e com linguagem própria (Flux).
  - FlowFuse Tables (PostgreSQL gerenciado do Node-RED): não tem plano gratuito e depende de internet.
  - SQLite: sem acesso simultâneo pela rede (Node-RED e db-writer em processos diferentes).
  - Grafana para os gráficos: bom para análise, mas seria uma segunda interface para operar e apresentar.
- **Rever se:** o volume crescer muito. A extensão TimescaleDB acrescenta retenção automática e
  agregação por hora sem mudar as tabelas.

## 11. Firmware: PlatformIO, Arduino e a biblioteca da Heltec

- **Arduino em vez de ESP-IDF puro:** a equipe já conhece e há bibliotecas prontas.
- **API `Radio` da Heltec** (`heltecautomation/Heltec ESP32 Dev-Boards`): é a da própria placa, com o
  SX1262 do V3 já configurado. Ver a decisão 13.
- **Versões fixas** (`espressif32@8.0.0`): uma atualização automática não quebra o build na véspera.
- **Comportamento do nó:**
  - STATUS a cada **10 s ±1 s** aleatório, para dois nós ligados juntos não ficarem colidindo.
  - STATUS por exceção: mudança de DI na hora e variação de AI ≥ 200 mV (2 % do fundo de escala).
  - **Mudança de DI é repetida até o ACK**, com espera que dobra (1, 2, 4, 8, 10 s) para não
    ocupar o canal se o gateway estiver desligado. STATUS periódico não pede ACK: o próximo chega em 10 s.
  - AI em mV do campo (0–10 000): o nó já aplica o fator 3,2 do divisor da PCB.
  - **Watchdog do loop** (`enableLoopWDT`): se o `loop()` travar por ~5 s, a placa reinicia (RNF09).
- **Offline após 3 períodos sem mensagem** (~33 s, detectado pelo `lora-ponte` no Pi): um pacote
  perdido isolado não gera alarme falso.

## 12. CI, CODEOWNERS e template de PR

- **CI (GitHub Actions):** a cada push e PR compila os cinco ambientes do firmware (`node`,
  `node_protoboard`, `gateway`, `gateway_wifi`, `gateway_legado`) e roda os testes do `lora-ponte`
  (56, inclusive o contrato de bytes C × Python e uma OTA ponta a ponta com o simulador) e do db-writer
  (26). Quebrar o trabalho de outro membro aparece antes do merge.
- **CODEOWNERS:** cada pasta tem um dono que é chamado para revisar (o banco, em `gateway/`, cai com o
  dono do gateway).
- **Template de PR:** pede "como foi testado" e "evidências", que vão direto para a apresentação.

## 13. Troca da RadioHead pela biblioteca da Heltec (10/11/2026)

Em 23/10 o plano passou a usar a RadioHead (`RH_SX126x` + `RHReliableDatagram`). Ela só funcionou no
Heltec V3 depois de três correções (espera do BUSY, DIO1 tratado fora da interrupção e TCXO). Em paralelo,
o firmware feito com a API `Radio` da própria Heltec funcionou na bancada com nó e gateway, e virou o
código principal.

- **O que se ganhou:** nenhuma correção no driver do rádio; um protocolo pequeno e todo nosso, fácil de
  explicar na arguição.
- **O que fizemos à mão:** ACK (só para mudança de DI, INFO e comandos), repetição e descarte de duplicados.
- **O código antigo** (`firmware/node`, `firmware/gateway-radio`, `lora_link`, `lora_protocol`) foi apagado;
  fica no histórico do git. Os guias daquela fase estão em [`historico/`](historico/README.md).

## 14. Gateway como modem LoRa e serviço lora-ponte no Pi (11/11/2026)

O Victor quer que "os nós conversem com o Node-RED" e que o gateway sirva só para dar alcance (o Pi não
tem rádio LoRa). Ficou assim:

- **Heltec do gateway = modem:** repassa todo quadro com `NET_ID` e CRC certos, com RSSI/SNR, e
  transmite o que o Pi mandar. Não conhece DI, DO, AI nem a tabela de nós.
- **`lora-ponte` (Python, systemd) no Pi = "servidor de rede":** decodifica, ACK, duplicados,
  offline, fila de comandos, OTA, MQTT por nó.

- **Por quê:** é o desenho do LoRaWAN (gateway que repassa + servidor de rede). Um nó com sensor novo
  muda só o `lora-ponte`, nunca o firmware do gateway. A lógica de rede ganhou testes automáticos no PC
  e um simulador para desenvolver sem placas.
- **Meio físico:** UART pelos pinos (GPIO14/15 do Pi ↔ 48/47 do Heltec), com Heltec e Pi na mesma caixa.
  A USB continua funcionando para bancada, e o Wi-Fi (UDP) existe como plano B e canal redundante
  (ambiente `gateway_wifi`). O modem fala por todos os canais ao mesmo tempo.
- **Mau contato:** heartbeat de 1 s nos dois sentidos; sem ele por 3,5 s o Pi publica o alarme
  `gateway/enlace` (`ok: false`) e, se houver outro canal, passa a usá-lo. Opcional: reset do modem pelo GPIO17.
- **Custo:** o ACK da DI passa a ser gerado no Pi (alguns milissegundos a mais, longe do 1 s de espera
  do nó) e há um programa a mais no Pi (instalado por `instalar.sh`; depois de um `git pull`, rodar de novo).
- **Alternativas descartadas:** MQTT direto no Heltec por Wi-Fi (o gateway teria de ficar perto do
  roteador e a lógica continuaria presa ao firmware); Node-RED lendo a serial (lógica sem testes e
  frágil a mau contato); HAT LoRa no SPI (hardware extra).

## 15. Aprovação de nós, sem edição de cadastro no painel (19/11/2026)

Nó novo é cadastrado sozinho, mas como `pendente`, e nada dele é gravado até alguém aprovar na página
*Aprovação de nós*. A tela de cadastro (renomear canais) foi retirada. Detalhes em
[`banco-de-dados.md`](banco-de-dados.md#aprovação-de-nós).

- **Por quê:** qualquer rádio na mesma frequência e com o mesmo `netId` entraria no histórico com o
  cadastro automático aberto. Com a aprovação, nada desconhecido é gravado. Só a **telemetria** cadastra
  nó novo (é a prova de que ele existe no rádio); `status`, `cmd/ack` ou um ID inventado não criam nó.
- **Permissões:** o usuário `dashboard` do banco só faz `SELECT` e `UPDATE` de `no.situacao` e
  `no.decidido_em`. Quem usa o painel não altera nem apaga dados.
- **Custo:** o RF12 (editar nome, descrição e unidade sem firmware) passou a ser só por SQL do
  administrador. O que um nó manda enquanto está pendente não é recuperado.
- **Mudança de schema:** foi a primeira migração (`gateway/db/migracoes/001-aprovacao-de-nos.sql`), porque o
  banco do Pi já existia; o teste `test_migracao.py` garante que as views dela são iguais às do schema.

## 16. Página Ao vivo lendo o MQTT direto (20/11/2026)

A página *Ao vivo* assina `idc/#` e mostra o estado de cada nó (sinótico, saídas, RSSI, saúde do gateway)
sem passar pelo banco. As outras páginas continuam lendo o banco.

- **Por quê:** o valor aparece na chegada da mensagem (RNF01: até 2 s), em vez de esperar a próxima
  consulta (5 a 30 s), e a página funciona mesmo se o db-writer parar. Os comandos das saídas saem por
  ela e só mudam na tela quando o STATUS do nó confirma.

## 17. Acesso remoto pelo Tailscale Funnel, com senha (01/12/2026)

O Node-RED do Pi é publicado em https://raspberrypi.tail2cfa7b.ts.net com HTTPS. O editor tem senha
(`admin`) e o dashboard também (`equipe`), com hash no `settings.js` do volume, fora do git.

- **Por quê:** endereço fixo e HTTPS sem abrir porta no roteador nem ter IP público, e funciona atrás de
  rede de faculdade e de celular. Só o Node-RED (e o caminho `/fw`, decisão 19) passa pelo túnel; MQTT e
  banco ficam fechados.
- **Restrição descoberta:** a rede cabeada da universidade tem um firewall Fortinet que bloqueia o
  Tailscale. Por isso o Pi usa o hotspot do celular para a internet.
- **Alternativas:** abrir porta no roteador (sem IP público, CGNAT); Cloudflare Tunnel (precisa de domínio,
  ou endereço temporário).

## 18. OTA: ordem pelo LoRa, imagem por Wi-Fi, SHA-256 e volta automática (01/12/2026, PR #19)

Detalhes em [`ota.md`](ota.md).

- **Por quê:** o firmware tem ~1,06 MB. Pelo LoRa seriam ~4.400 pacotes, ~30 min com o canal 100 % ocupado
  (uns 2 dias respeitando 1 % de ocupação), com os outros nós sem falar. O LoRa leva só a ordem (45 bytes:
  tamanho e SHA-256) e o nó baixa o arquivo por Wi-Fi em segundos.
- **Integridade:** o nome do arquivo no servidor é o SHA-256 e a ordem leva o hash inteiro; o nó calcula o
  SHA-256 enquanto grava e descarta a imagem se não bater.
- **Imagem ruim:** a nova vai na partição livre e precisa se confirmar com o gateway; se reiniciar 3 vezes
  sem confirmar ou passar 5 min, o nó volta sozinho para a anterior.
- **Alternativa descartada:** o PR #11, outra implementação de OTA (com assinatura dos quadros LoRa e OTA do
  modem). As duas não podiam entrar juntas; ficou a que foi demonstrada na placa. A assinatura dos quadros
  pode voltar num PR próprio.

## 19. OTA pela internet, com reserva na rede local (04/12/2026)

Com `OTA_URL_BASE`, o nó entra numa rede com internet (o hotspot do celular) e baixa
`https://<pi>.ts.net/fw/<sha256>.bin`; o Funnel publica só esse caminho do servidor de firmware. Se falhar,
tenta a reserva: a rede `IDC-OTA`, criada pelo próprio Pi (`http://10.42.0.1:8070`).

- **Por quê:** a rede `IDC-OTA` ocupa o Wi-Fi do Pi, que então não consegue usar o hotspot do celular, e o
  acesso remoto cai (o cabo da universidade bloqueia o Tailscale, decisão 17). Pela internet, Pi, nó e painel
  usam a mesma rede.
- **HTTPS sem conferir o certificado:** quem garante a imagem é o SHA-256 que veio pelo LoRa.
- **Regra a lembrar:** a rede usada numa OTA é a da versão que está rodando no nó.

## 20. Firmware enviado e gerenciado pelo painel (04/12/2026)

A página *Firmware (OTA)* envia o `.bin` para o Pi, lista e apaga as versões guardadas (*Firmwares no
servidor*) e pede a atualização de um nó.

- **Por quê:** sem SSH nem `scp`, e funciona pelo endereço público.
- **Rota HTTP em vez do componente de arquivo:** o componente do Dashboard 2.0 limita o arquivo a 1 MB, e o
  `.bin` tem ~1,06 MB. O quadro manda o arquivo para a rota `POST /ota/enviar` do Node-RED (mesmo login do
  dashboard, limite de 5 MB), que publica `gateway/ota/enviar/<nome>`; o `lora-ponte` confere de novo e grava.
- **Gerenciamento:** o `lora-ponte` recusa um nome que já existe com outro conteúdo e não deixa apagar um
  arquivo que está numa OTA em andamento.

## 21. Pinagem escolhida na compilação (02 e 04/12/2026)

Em 02/12 os pinos da placa rev A foram remapeados para reduzir os jumpers de 13 para 8 (DI 4/5/6/7, DO 47/48,
I²C 33/34). A montagem em protoboard continuou com os pinos antigos (DI 47/48/33/34, DO 4/5, I²C 41/42).

- **Por quê:** um código só, com as duas pinagens em `pinos.h` e o ambiente `node_protoboard` definindo a
  antiga. O nome do `.bin` leva a pinagem (`-placa` / `-protoboard`), porque a versão na tela não a mostra.

## 22. PCB caseira de face simples e caixa impressa (26/11 a 04/12/2026)

- **PCB:** face simples, 125 × 95 mm, 8 jumpers de fio, pensada para a equipe fazer em casa por
  transferência térmica (arquivos em `hardware/fabricacao/rev-a/`). A saída 0–10 V e o RS-485 (fase 2) continuam no esquemático,
  mas ficaram fora da placa para caber numa face só. Detalhes e cálculos em `hardware/`.
- **Caixa:** modelo paramétrico (CadQuery) gerado a partir do layout do KiCad, presa em trilho DIN, com
  G-codes prontos em PLA e ABS. Vale o desafio de encapsulamento.

## Pendências conhecidas

| Item | Situação | Responsável |
| --- | --- | --- |
| Evidências da apresentação | `docs/evidencias/` vazia: guardar o vídeo da OTA (V12) e prints dos demais testes | Equipe |
| Testes V01–V11 | Sem resultado registrado em [`testes/README.md`](testes/README.md) | Equipe |
| OTA pela internet | Download pelo `/fw` confirmado (HTTP 200); registrar uma atualização concluída por esse caminho | Bruno / Fábio |
| Calibração das AI (`AI_FATOR` em `pinos.h`) | Fator teórico 3,2; a calibração de 2 pontos (meta de 1 %) não está no firmware | Victor |
| Monitor do 24 V (AIN2) | Previsto na placa, mas o firmware não lê | Victor |
| Diagnóstico (RF17) | Falta o motivo do reset do nó (erro de ADC já aparece como AI sem leitura) | Victor |
| PCB | Fabricação e teste por blocos; os `ERC.rpt` e `DRC.rpt` de 02/12 registram itens a conferir ([`hardware/pcb-node`](../hardware/pcb-node/README.md)) | Victor |
| Banco com dados reais (V11, 1 h) | Testado com o simulador do `lora-ponte`; falta com placas | Lucas |
| BPMN do db-writer | `docs/modelos/gravacao-db-writer.bpmn` é anterior à aprovação de nós | Lucas |
| Assinatura dos quadros LoRa | Estava no PR #11 (fechado); pode voltar num PR próprio | — |
