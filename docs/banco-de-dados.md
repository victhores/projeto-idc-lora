# Banco de dados (histórico)

PostgreSQL 16 no Docker do gateway. Guarda o cadastro dos nós e canais, a telemetria, os estados e os
diagnósticos que o `lora-ponte` publica no MQTT (RF16), e entrega ao FlowFuse Dashboard consultas
prontas para cada tela. Por que PostgreSQL: [decisão 10](decisoes-tecnicas.md). Aprender a mexer no
banco: [`guia-banco-de-dados.md`](guia-banco-de-dados.md). Telas: [`guia-dashboard.md`](guia-dashboard.md).

```
modem LoRa ──> lora-ponte ──MQTT──> Mosquitto ──> db-writer ──INSERT──> PostgreSQL
                                        │                                   │ SELECT / aprovação de nós
                                        └────── ao vivo e comandos ──> Node-RED + FlowFuse Dashboard
```

| Peça | Onde |
| --- | --- |
| Schema: tabelas, gatilho, funções e views | [`gateway/db/01-schema.sql`](../gateway/db/01-schema.sql) |
| Cadastro de exemplo (nó `1111`, antigo `tags.json`) | [`gateway/db/02-exemplo.sql`](../gateway/db/02-exemplo.sql) |
| Usuário `dashboard` e permissões | [`gateway/db/03-usuario-dashboard.sh`](../gateway/db/03-usuario-dashboard.sh) |
| Migrações para banco já existente | [`gateway/db/migracoes/`](../gateway/db/migracoes/) |
| Gravação MQTT → banco | [`gateway/db-writer/`](../gateway/db-writer/) |
| Formato das mensagens (contrato de entrada) | [`topicos-mqtt.md`](topicos-mqtt.md) |
| Dados de teste sem placas | simulador do `lora-ponte` ([guia do Pi, seção 10](gateway-raspberry-pi.md)) |
| Telas do painel (Visão geral, Nó, Aprovação de nós) | [`cloud/node-red/flows.json`](../cloud/node-red/flows.json) |
| Processo de gravação em BPMN (Camunda 8) | [`docs/modelos/gravacao-db-writer.bpmn`](modelos/gravacao-db-writer.bpmn): **anterior à aprovação de nós** (não tem o "nó aprovado?"); o processo atual está em [Aprovação de nós](#aprovação-de-nós) |

## Como conectar

| Campo | Valor |
| --- | --- |
| Host | `postgres` (de dentro do Docker) ou `localhost` / IP do Pi (de fora) |
| Porta | `5432` |
| Banco | `historico` (`POSTGRES_DB`) |
| Usuário do Node-RED | `dashboard`, senha `DASHBOARD_DB_PASSWORD` do `gateway/.env` |
| Usuário administrador | `POSTGRES_USER` / `POSTGRES_PASSWORD` (db-writer e manutenção) |

O Node-RED do compose já recebe essas informações pelas variáveis `PGHOST`, `PGPORT`, `PGDATABASE`,
`PGUSER` e `PGPASSWORD`; o flow não guarda senha nenhuma.

## Modelo

```mermaid
erDiagram
    gateway ||--o{ no : possui
    gateway ||--o{ status_gateway : registra
    gateway ||--o{ status_enlace : registra
    no ||--|{ canal : tem
    no ||--o{ telemetria : envia
    no ||--o{ status_no : registra
    no ||--o{ diag_no : registra
    no ||--o{ comando_ack : recebe

    gateway {
        text id PK
        text descricao
    }
    no {
        text gateway_id PK, FK
        text id PK
        text nome
        text descricao
        boolean habilitado
        integer periodo_s
        text situacao
        timestamptz decidido_em
        timestamptz visto_em
        smallint ultimo_rssi
    }
    canal {
        text gateway_id PK, FK
        text no_id PK, FK
        text canal PK
        text tipo
        text nome
        text unidade
        integer mv_min_mv_max
        real eng_min_eng_max
        boolean escrita
    }
    telemetria {
        timestamptz ts PK
        text gateway_id PK, FK
        text no_id PK, FK
        text motivo
        smallint di1_di4
        smallint do1_do2
        integer ai1_mv_ai2_mv
        smallint rssi
        real snr
        integer perdidos
    }
    status_no {
        timestamptz ts PK
        text gateway_id PK, FK
        text no_id PK, FK
        boolean online
    }
    diag_no {
        timestamptz ts PK
        text gateway_id PK, FK
        text no_id PK, FK
        integer recebidos
        integer perdidos
        integer duplicados
        smallint rssi
        real snr
    }
    comando_ack {
        bigint id PK
        timestamptz ts
        text gateway_id FK
        text no_id FK
        integer cmd_id
        text resultado
        smallint tentativas
        text erro
    }
    status_gateway {
        timestamptz ts PK
        text gateway_id PK, FK
        boolean online
    }
    status_enlace {
        timestamptz ts PK
        text gateway_id PK, FK
        boolean ok
        text canal_ativo
    }
```

### Tabelas

| Tabela | Uma linha por | Origem (MQTT, publicado pelo `lora-ponte`) |
| --- | --- | --- |
| `gateway` | gateway | criado pelo db-writer na primeira mensagem |
| `no` | nó (`id` = nodeId de 4 dígitos hex, ex.: `1A2B`) | criado pelo db-writer na primeira **telemetria** do nó (RNF11), como `pendente`; aprovado ou rejeitado pelo dashboard (ver [Aprovação de nós](#aprovação-de-nós)) |
| `canal` | canal de um nó (8 por nó) | gatilho `no_cria_canais` ao criar o nó; nome, unidade e escala só pelo administrador do banco (SQL) |
| `telemetria` | STATUS do nó (~10 s, ou na hora quando DI/AI mudam) | `idc/<gw>/node/<id>/telemetry` |
| `status_no` | mudança de online/offline | `idc/<gw>/node/<id>/status` |
| `diag_no` | contadores do nó a cada 60 s | `idc/<gw>/node/<id>/diag` |
| `comando_ack` | resultado de um comando de saída | `idc/<gw>/node/<id>/cmd/ack` |
| `status_gateway` | mudança de estado do serviço `lora-ponte` | `idc/<gw>/gateway/status` (inclui o LWT) |
| `status_enlace` | mudança da saúde do enlace Pi ↔ modem (`ok = false` = alarme) | `idc/<gw>/gateway/enlace` |

Os canais são numerados a partir de 1, como na tela do nó e no tópico `cmd/do/<n>`: `di1`…`di4`,
`do1`, `do2`, `ai1`, `ai2`. No JSON, `di[0]` é o `di1`.

### Aprovação de nós

Nenhum nó desconhecido entra no histórico sem autorização:

| Situação (`no.situacao`) | Como chega nela | O db-writer grava os dados? | Aparece nas telas? |
| --- | --- | --- | --- |
| `pendente` | sozinho, na primeira telemetria de um nodeId novo | **não** (só atualiza `visto_em` e `ultimo_rssi`) | na *Aprovação de nós*, num aviso da *Visão geral* e na *Ao vivo* (cartão marcado "aguardando aprovação", sem comandos) |
| `aprovado` | botão *Aprovar* no dashboard | sim: telemetria, status, diag e cmd/ack | em todas |
| `rejeitado` | botão *Rejeitar* no dashboard | não, e não volta a aparecer como pendente | na lista de decididos e na *Ao vivo* (marcado "rejeitado") |

- Só a **telemetria** cadastra nó novo: é a prova de que o nó existe no rádio. `status`, `diag` e
  `cmd/ack` de um id desconhecido são ignorados (um `cmd` mandado para um id inventado não cria nó).
- O botão *Voltar para aguardando* desfaz uma decisão: o nó volta a `pendente` e para de ter dados gravados.
- O que chegou enquanto o nó estava pendente **não é recuperado**: a gravação começa na aprovação.
- Tópicos do gateway (`gateway/status`, `gateway/enlace`) não dependem de aprovação.

### Views (consultas prontas para as telas)

Todas mostram **só nós aprovados**.

| View | Uma linha por | Usada para |
| --- | --- | --- |
| `v_estado_no` | nó | online, último contato, último motivo, RSSI/SNR e últimas leituras (RF13) |
| `v_estado_canal` | canal | valor atual de cada canal com nome e unidade do cadastro (RF11) |
| `v_leitura` | canal × leitura | histórico já convertido para a unidade de engenharia (RF16); **sempre filtrar por `no_id` e `ts`** |
| `v_diagnostico_no` | nó | leituras, perdidos, RSSI médio, quedas, reinícios e comandos com `cmd/ack` diferente de `ok` (falhou ou inválido) nas últimas 24 h (RF17) |

Funções usadas pelas views: `bruto_canal(telemetria, 'ai1')` pega o valor bruto de um canal numa
linha de telemetria; `valor_eng(bruto, canal)` converte mV para a unidade do canal pela escala
`mv_min..mv_max → eng_min..eng_max`.

### Colunas de `telemetria`

| Coluna | Tipo | Unidade | Descrição |
| --- | --- | --- | --- |
| `ts` | timestamptz | — | horário do Pi no recebimento (`ts` do JSON) |
| `gateway_id`, `no_id` | text | — | quem enviou (`no_id` = nodeId, ex.: `1A2B`) |
| `seq` | integer | — | sequência do pacote |
| `motivo` | text | — | `periodico`, `mudanca_di`, `mudanca_ai`, `resposta_cmd` ou `boot` (reinício do nó) |
| `di1`…`di4` | smallint | 0/1 | entradas digitais |
| `do1`, `do2` | smallint | 0/1 | estado **real** das saídas, lido no nó |
| `ai1_mv`, `ai2_mv` | integer | mV | entradas analógicas no borne, **valor bruto** (0–10000); vazio = sensor sem leitura |
| `rssi` | smallint | dBm | força do sinal |
| `snr` | real | dB | relação sinal/ruído |
| `perdidos` | integer | — | pacotes deste nó perdidos desde o anterior |
| `recebido_em` | timestamptz | — | quando o db-writer gravou |

### Permissões do usuário `dashboard` (RNF10)

| Pode | Não pode |
| --- | --- |
| `SELECT` em todas as tabelas e views | inserir ou apagar qualquer coisa |
| `UPDATE` de `situacao` e `decidido_em` em `no` (aprovar/rejeitar) | editar nome, descrição ou qualquer coisa de `canal` |
| | alterar telemetria, status ou diagnóstico |

Comandos de saída **não** passam pelo banco: o dashboard publica no MQTT (`cmd/do/<n>`) e o
`lora-ponte` responde em `cmd/ack`, que o db-writer grava.

### Regras

- **Valores brutos.** A escala fica em `canal`. Mudar a escala não estraga o histórico: a view reconverte.
- **Horário com fuso.** `timestamptz` guarda o instante exato; o dashboard mostra no horário de Brasília.
- **Sem duplicados.** `telemetry` e `diag` são retidos no broker e chegam de novo a cada reconexão; a
  chave `(gateway_id, no_id, ts)` descarta a repetição.
- **Estados só quando mudam.** `status_no`, `status_gateway` e `status_enlace` guardam transições, não repetições.
- **Nó novo aparece sozinho, mas pendente**, com 8 canais de nome padrão (DI1…AI2). Os dados só são
  gravados depois de aprovado pelo dashboard. Nomes de nó e canal não são editados pelo dashboard;
  se precisar, o administrador muda por SQL (exemplo nas consultas abaixo).
- **Mudança no schema** (renomear ou apagar coluna, tabela ou view) precisa de aprovação do Bruno,
  como já vale para o protocolo e os tópicos MQTT. Mudança no formato do MQTT precisa de aprovação do Lucas.

## Consultas de referência

```sql
-- Estado de cada nó (RF13)
SELECT no_id, nome, online, ultimo_contato, ultimo_motivo, rssi FROM v_estado_no ORDER BY no_id;

-- Canais de um nó com nome e unidade (RF11)
SELECT canal, nome, valor, unidade FROM v_estado_canal WHERE no_id = '1111' ORDER BY canal;

-- Tendência das analógicas na última hora, já em unidade de engenharia (RF16)
SELECT ts, nome, valor, unidade
FROM v_leitura
WHERE no_id = '1111' AND tipo = 'ai' AND ts > now() - interval '1 hour'
ORDER BY ts;

-- Diagnóstico das últimas 24 h (RF17)
SELECT * FROM v_diagnostico_no ORDER BY no_id;

-- Comandos e confirmações (RF14)
SELECT ts, no_id, cmd_id, resultado, tentativas FROM comando_ack ORDER BY ts DESC LIMIT 20;

-- Alarmes do enlace com o modem
SELECT ts, ok, canal_ativo FROM status_enlace ORDER BY ts DESC LIMIT 20;

-- Lacunas maiores que 30 s (V11)
SELECT no_id, ts, intervalo
FROM (SELECT no_id, ts, ts - lag(ts) OVER (PARTITION BY no_id ORDER BY ts) AS intervalo
      FROM telemetria WHERE ts > now() - interval '1 hour') x
WHERE intervalo > interval '30 seconds';

-- Nós aguardando aprovação
SELECT id, criado_em AS primeiro_contato, visto_em, ultimo_rssi FROM no WHERE situacao = 'pendente';

-- Aprovar um nó (o que o botão Aprovar faz; o usuário dashboard pode)
UPDATE no SET situacao = 'aprovado', decidido_em = now() WHERE gateway_id = 'gw1' AND id = '1A2B';

-- Renomear um canal (só o administrador, POSTGRES_USER; não há tela para isso)
UPDATE canal SET nome = 'Bomba', unidade = NULL
WHERE gateway_id = 'gw1' AND no_id = '1111' AND canal = 'di3';
```

## Operação

```bash
cd gateway
docker compose up -d                                   # Mosquitto, Node-RED, PostgreSQL, db-writer
docker compose logs -f db-writer                       # ver a gravação
docker compose exec postgres psql -U idc -d historico  # abrir o SQL (\dt tabelas, \dv views, \q sai)
```

Sem placas, os dados vêm do simulador do `lora-ponte` (passo a passo em
[`guia-banco-de-dados.md`](guia-banco-de-dados.md), seção 1).

Os arquivos de `gateway/db/` só rodam com o volume vazio. Para recriar o banco do zero
(apaga todos os dados):

```bash
docker compose rm -sf postgres db-writer
docker volume rm gateway_postgres-data
docker compose up -d postgres db-writer
```

Com o banco já em uso, mudanças no schema vão num arquivo de `gateway/db/migracoes/` (com
`ALTER TABLE` / `CREATE OR REPLACE VIEW`, que possa rodar mais de uma vez) **e também no
`01-schema.sql`**, para quem subir do zero ter o mesmo banco. O Postgres ignora a pasta
`migracoes/` na primeira subida; ela é aplicada à mão:

```bash
cd gateway
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < db/migracoes/001-aprovacao-de-nos.sql
```

| Migração | O que faz |
| --- | --- |
| `001-aprovacao-de-nos.sql` | aprovação de nós (`no.situacao`); views só com aprovados; `dashboard` só aprova/rejeita. Os nós que já existiam ficam `pendente` |

## Pendências

| Item | Situação |
| --- | --- |
| Teste V11 com placas reais (1 h) | Testado com o simulador do `lora-ponte`; falta bancada |
| Retenção (apagar dados antigos) | Desnecessária no volume atual (~1 milhão de linhas/mês); TimescaleDB se precisar |
| Motivo do reset do nó | O firmware ainda não manda (o erro de ADC já chega: AI sem leitura vira `NULL`) |
| BPMN do db-writer | Atualizar `docs/modelos/gravacao-db-writer.bpmn` com a aprovação de nós |
