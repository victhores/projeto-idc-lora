# Contexto do projeto para agentes de IA

Lido automaticamente por Claude Code (via `CLAUDE.md`), Codex, Cursor e Copilot. Serve para qualquer
agente da equipe se situar sem reler a conversa de ninguém. Estado em **01/12/2026**; entrega e
apresentação em **04/12/2026**. Responda sempre em português.

## O que é

Projeto final de Internet das Coisas (UNIFESP, ICT São José dos Campos): nós LoRa leem sinais
industriais (4 DI 24 V, 2 DO, 2 AI 0–10 V) e mandam a um gateway Raspberry Pi 4, que publica em MQTT;
o Node-RED (FlowFuse Dashboard) supervisiona e um PostgreSQL guarda o histórico.

```
Nó Heltec V3 ──LoRa 916,8 MHz──> Heltec V3 (modem) ──UART──> lora-ponte (Pi, systemd)
    ──MQTT idc/<gw>/...──> Mosquitto ──┬──> db-writer ──> PostgreSQL ──> Node-RED (telas que leem o banco)
                                       └──────────────────────────────> Node-RED (página Ao vivo, MQTT direto)
```

Tudo do gateway roda no **Raspberry Pi** (Docker Compose em `gateway/` + serviço `lora-ponte`). O PC
de cada um serve só para desenvolver.

## Quem é dono de quê

| Pessoa | GitHub | Parte | Pastas |
| --- | --- | --- | --- |
| Victor | @victhores (dono do repositório) | hardware, PCI, firmware do nó e do modem | `hardware/`, `firmware/` |
| Fábio | @fmandrade-cmd | gateway no Pi (`lora-ponte`, Docker) | `gateway/` |
| Bruno | @shioheii | nuvem e interface (Node-RED), documentação | `cloud/node-red/`, `docs/` |
| Lucas | — | banco de dados e histórico | `gateway/db/`, `gateway/db-writer/` |

`.github/CODEOWNERS` marca o revisor de cada pasta. Mudança de schema do banco precisa do dono do banco;
mudança de protocolo LoRa ou de tópico MQTT precisa dos dois lados.

## Onde está cada coisa

| Assunto | Arquivo |
| --- | --- |
| Requisitos e critérios do professor | `docs/requisitos.md` |
| Arquitetura e decisões | `docs/arquitetura.md`, `docs/decisoes-tecnicas.md` |
| Protocolo LoRa (nó ↔ gateway) | `docs/protocolo-lora.md`, `firmware/no-gateway/lib/protocolo/protocolo.h` (espelhado em `gateway/lora-ponte/lora_ponte/protocolo.py`) |
| Enlace modem ↔ Pi (linhas `$TIPO,...*CRC`) | `docs/enlace-modem-pi.md` |
| Tópicos e payloads MQTT (contrato) | `docs/topicos-mqtt.md` |
| Montar e operar o Pi (fiação, UART, Docker, Tailscale, senha, problemas comuns) | `docs/gateway-raspberry-pi.md` |
| Banco: tabelas, views, aprovação de nós, migrações | `docs/banco-de-dados.md`, `gateway/db/` |
| Telas do Node-RED | `docs/guia-dashboard.md`, `cloud/node-red/flows.json` |
| PCI e encapsulamento | `hardware/pcb-node/`, `hardware/enclosure/` |

## Como rodar

**No Pi** (dentro de `~/projeto-idc-lora/gateway`):

```bash
git pull
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < db/migracoes/001-aprovacao-de-nos.sql   # idempotente
docker compose up -d --build        # Mosquitto, Node-RED, PostgreSQL, db-writer
docker compose restart node-red     # o Node-RED só lê o flows.json ao iniciar
```

O `lora-ponte` roda fora do Docker, como serviço: `sudo systemctl status lora-ponte`,
`journalctl -u lora-ponte -f`, configuração em `/etc/lora-ponte.env`.

**No PC, sem placas:** o mesmo compose sobe no Docker Desktop; o simulador do `lora-ponte` faz o papel
do modem e dos nós (`docs/guia-dashboard.md`, seção "Como rodar").

## Nuvem: acesso remoto (feito em 01/12/2026)

O Node-RED do Pi está publicado na internet pelo **Tailscale Funnel** (conta Tailscale em que o Pi foi logado com `sudo tailscale up`):

| O quê | Endereço | Usuário |
| --- | --- | --- |
| Dashboard | https://raspberrypi.tail2cfa7b.ts.net/dashboard/ | `equipe` |
| Editor de flows | https://raspberrypi.tail2cfa7b.ts.net/ | `admin` |

- **As senhas não ficam no git.** Peça à equipe; nunca escreva senha em arquivo versionado, commit,
  PR ou issue.
- A senha fica só como hash em `/data/settings.js`, no volume Docker do Node-RED (`adminAuth` e
  `httpNodeAuth`). Apagar o volume apaga a senha, e o Node-RED volta a ficar aberto na internet.
- Ligar, desligar e trocar a senha: `docs/gateway-raspberry-pi.md`, seção 9.
- Só a porta 1880 passa pelo túnel. Não exponha 1883 (MQTT) nem 5432 (PostgreSQL).

## Regras que já custaram caro (não quebre)

- **Aprovação de nós.** Nó novo entra no banco como `pendente` e **nada dele é gravado** até alguém
  aprovar na página *Aprovação de nós*. Só telemetria cadastra nó novo. As views do dashboard mostram só
  nós `aprovado`. Não existe tela para editar nome ou canal (decisão de 19/11; RF12 ficou só por SQL).
- **Mudança de schema** vai em dois lugares: um arquivo novo e idempotente em `gateway/db/migracoes/`
  (o banco do Pi já existe) **e** o `gateway/db/01-schema.sql` (para quem sobe do zero). As views da
  migração 001 são cópia das do schema; o teste `gateway/db-writer/tests/test_migracao.py` confere.
- **O usuário `dashboard` do banco** só faz `SELECT` e `UPDATE` de `no.situacao` / `no.decidido_em`.
  Não amplie permissão sem combinar.
- **`msg.params` no Node-RED:** se a mensagem de uma consulta com `$1…` seguir para outra consulta sem
  parâmetros, o PostgreSQL recusa ("bind message supplies N parameters"). Para encadear, mande uma
  mensagem nova (`return [aviso, {}]`).
- **`flows.json` é montado direto do repositório:** cada *Deploy* no editor grava no arquivo
  versionado. As credenciais (ex.: senha do broker MQTT, usuário `nodered`) ficam em `flows_cred.json`,
  fora do git.
- **Quebra de linha:** `.gitattributes` força LF em `.sh`, `.sql`, `.conf` e `Dockerfile`. Com CRLF, o
  `03-usuario-dashboard.sh` não executa no container e o usuário `dashboard` não é criado.
- **Trocar de branch não atualiza os containers:** rode `docker compose up -d --build` e
  `docker compose restart node-red`.
- **Senhas do PostgreSQL** (`.env`) só valem na primeira subida (volume vazio). Trocar depois exige
  `ALTER USER` ou recriar o volume.
- **Testes antes de PR:** `pytest gateway/db-writer` e `pytest gateway/lora-ponte/tests`; o CI também
  compila o firmware (`pio run -d firmware/no-gateway -e node -e gateway -e gateway_wifi -e gateway_legado`).
- **Commits e PRs:** branch `feat/<parte>-<assunto>` ou `docs/<assunto>`, PR para `main` com o
  template de `.github/pull_request_template.md`. Não faça merge de PR de outra pessoa sem ela pedir.

## Situação frente ao que o professor pede (01/12/2026)

Obrigatórios (sem qualquer um, o projeto conta como "não entregue"):

| Item | Situação |
| --- | --- |
| Levantamento de requisitos | feito (`docs/requisitos.md`) |
| Git | feito |
| Nuvem com Node-RED (vale 2 pontos, com MQTT) | feito e acessível pela internet, com senha |
| Comunicação LoRa | feito (nós → modem → `lora-ponte`) |
| Documentação da PCI | esquemático, BOM e ERC na `main`; PCB roteada no PR #15 (aberto); `hardware/fabricacao/` vazia |
| Apresentação com evidências | **falta**: `docs/evidencias/` vazia; a apresentação precisa da contribuição de cada membro |

Desafios (+1 ponto cada, se demonstrados funcionando):

| Desafio | Situação |
| --- | --- |
| Atualização remota de firmware (OTA) | código no PR #11 (aberto); falta merge e demonstração |
| Banco de dados de histórico | feito (PostgreSQL + db-writer + aprovação de nós) |
| Encapsulamento impresso | caixa para trilho DIN na `main` (`hardware/enclosure/`); falta imprimir |

PRs abertos: #15 (PCB), #11 (OTA + assinatura dos quadros LoRa), #6 (esquemático; conflita com a `main`
e precisa ser refeito pelo Victor).
