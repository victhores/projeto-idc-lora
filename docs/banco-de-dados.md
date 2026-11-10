# Banco de dados (histórico)

PostgreSQL 16 no Docker do gateway. Guarda o cadastro dos nós e canais, a telemetria e os estados
online/offline (RF16), e entrega ao FlowFuse Dashboard consultas prontas para cada tela.
Por que PostgreSQL: [decisão 10](decisoes-tecnicas.md). Aprender a mexer no banco:
[`guia-banco-de-dados.md`](guia-banco-de-dados.md). Telas: [`guia-dashboard.md`](guia-dashboard.md).

```
lora-bridge / simulador ──MQTT──> Mosquitto ──> db-writer ──INSERT──> PostgreSQL
                                      │                                   │ SELECT / UPDATE do cadastro
                                      └────────── ao vivo ──────> Node-RED + FlowFuse Dashboard
```

| Peça | Onde |
| --- | --- |
| Schema: tabelas, gatilho, funções e views | [`gateway/db/01-schema.sql`](../gateway/db/01-schema.sql) |
| Cadastro de exemplo (nó 03, antigo `tags.json`) | [`gateway/db/02-exemplo.sql`](../gateway/db/02-exemplo.sql) |
| Usuário `dashboard` e permissões | [`gateway/db/03-usuario-dashboard.sh`](../gateway/db/03-usuario-dashboard.sh) |
| Gravação MQTT → banco | [`gateway/db-writer/`](../gateway/db-writer/) |
| Dados de teste sem hardware | [`gateway/simulador/simular_nos.py`](../gateway/simulador/simular_nos.py) |
| Telas de exemplo lendo o banco | [`cloud/node-red/flows.json`](../cloud/node-red/flows.json) |
| Processo de gravação em BPMN (Camunda 8) | [`docs/modelos/gravacao-db-writer.bpmn`](modelos/gravacao-db-writer.bpmn) |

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
    no ||--|{ canal : tem
    no ||--o{ telemetria : envia
    no ||--o{ status_no : registra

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
        smallint di0_di3
        smallint do0_do1
        integer ai0_mv_ai1_mv
        smallint rssi
        integer uptime_s
    }
    status_no {
        timestamptz ts PK
        text gateway_id PK, FK
        text no_id PK, FK
        boolean online
    }
    status_gateway {
        timestamptz ts PK
        text gateway_id PK, FK
        boolean online
    }
```

### Tabelas

| Tabela | Uma linha por | Quem escreve |
| --- | --- | --- |
| `gateway` | gateway | db-writer, na primeira mensagem |
| `no` | nó | db-writer, na primeira mensagem do nó (RNF11); nome e descrição pelo dashboard (RF12) |
| `canal` | canal de um nó (8 por nó) | gatilho `no_cria_canais` ao criar o nó; nome, unidade e escala pelo dashboard (RF11, RF12) |
| `telemetria` | mensagem de telemetria (~10 s por nó) | db-writer (`idc/<gw>/node/<id>/telemetry`, só `type = "telemetry"`) |
| `status_no` | mudança de online/offline | db-writer (`idc/<gw>/node/<id>/status`) |
| `status_gateway` | mudança de estado do gateway | db-writer (`idc/<gw>/gateway/status`, inclui o LWT) |

### Views (consultas prontas para as telas)

| View | Uma linha por | Usada para |
| --- | --- | --- |
| `v_estado_no` | nó | online, último contato, RSSI e últimas leituras (RF13) |
| `v_estado_canal` | canal | valor atual de cada canal com nome e unidade do cadastro (RF11) |
| `v_leitura` | canal × leitura | histórico já convertido para a unidade de engenharia (RF16); **sempre filtrar por `no_id` e `ts`** |
| `v_diagnostico_no` | nó | leituras, RSSI médio, quedas e reinícios nas últimas 24 h (RF17) |

Funções usadas pelas views: `bruto_canal(telemetria, 'ai0')` pega o valor bruto de um canal numa
linha de telemetria; `valor_eng(bruto, canal)` converte mV para a unidade do canal pela escala
`mv_min..mv_max → eng_min..eng_max`.

### Colunas de `telemetria`

| Coluna | Tipo | Unidade | Descrição |
| --- | --- | --- | --- |
| `ts` | timestamptz | UTC | horário gerado pelo gateway (`ts` do JSON) |
| `gateway_id`, `no_id` | text | — | quem enviou (`no_id` em hex com 2 dígitos, ex.: `03`) |
| `seq` | smallint | — | id da mensagem na RadioHead (0–255) |
| `di0`…`di3` | smallint | 0/1 | entradas digitais |
| `do0`, `do1` | smallint | 0/1 | saídas digitais |
| `ai0_mv`, `ai1_mv` | integer | mV | entradas analógicas, **valor bruto** (0–10000) |
| `rssi` | smallint | dBm | força do sinal |
| `snr` | real | dB | vazio até o lora-bridge publicar |
| `uptime_s` | integer | s | tempo ligado; se diminuir, o nó reiniciou |
| `recebido_em` | timestamptz | UTC | quando o db-writer gravou |

### Permissões do usuário `dashboard` (RNF10)

| Pode | Não pode |
| --- | --- |
| `SELECT` em todas as tabelas e views | inserir ou apagar qualquer coisa |
| `UPDATE` de `nome`, `descricao`, `habilitado`, `periodo_s` em `no` | mudar chaves ou o `tipo` de um canal |
| `UPDATE` de `nome`, `descricao`, `unidade`, escala e `escrita` em `canal` | alterar telemetria ou status |

### Regras

- **Valores brutos.** A escala fica em `canal`. Mudar a escala (RF12) não estraga o histórico: a view reconverte.
- **Horário em UTC.** O dashboard converte para o horário de Brasília na tela.
- **Status só quando muda.** O db-writer ignora status repetido (o MQTT reenvia o status retido a cada reconexão).
- **Sem duplicados.** A chave `(gateway_id, no_id, ts)` descarta a mesma leitura gravada duas vezes.
- **Nó novo aparece sozinho**, com 8 canais de nome padrão, até alguém renomear pelo dashboard.
- **Mudança no schema** (renomear ou apagar coluna, tabela ou view) precisa de aprovação do Bruno,
  como já vale para o protocolo e os tópicos MQTT.

## Consultas de referência

```sql
-- Estado de cada nó (RF13)
SELECT no_id, nome, online, ultimo_contato, rssi FROM v_estado_no ORDER BY no_id;

-- Canais de um nó com nome e unidade (RF11)
SELECT canal, nome, valor, unidade FROM v_estado_canal WHERE no_id = '03' ORDER BY canal;

-- Tendência das analógicas na última hora, já em unidade de engenharia (RF16)
SELECT ts, nome, valor, unidade
FROM v_leitura
WHERE no_id = '03' AND tipo = 'ai' AND ts > now() - interval '1 hour'
ORDER BY ts;

-- Diagnóstico das últimas 24 h (RF17)
SELECT * FROM v_diagnostico_no ORDER BY no_id;

-- Lacunas maiores que 30 s (V11)
SELECT no_id, ts, intervalo
FROM (SELECT no_id, ts, ts - lag(ts) OVER (PARTITION BY no_id ORDER BY ts) AS intervalo
      FROM telemetria WHERE ts > now() - interval '1 hour') x
WHERE intervalo > interval '30 seconds';

-- Renomear um canal (o que a tela de cadastro faz, RF12)
UPDATE canal SET nome = 'Bomba', unidade = NULL
WHERE gateway_id = 'gw1' AND no_id = '03' AND canal = 'di2';
```

## Operação

```bash
cd gateway
docker compose up -d                                   # sobe tudo (Mosquitto, Node-RED, PostgreSQL, db-writer)
docker compose logs -f db-writer                       # ver a gravação
docker compose exec postgres psql -U idc -d historico  # abrir o SQL (\dt tabelas, \dv views, \q sai)
```

Os arquivos de `gateway/db/` só rodam com o volume vazio. Para recriar o banco do zero
(apaga todos os dados):

```bash
docker compose rm -sf postgres db-writer
docker volume rm gateway_postgres-data
docker compose up -d postgres db-writer
```

Com o banco já em uso, mudanças no schema são feitas com `ALTER TABLE` / `CREATE OR REPLACE VIEW`
e **copiadas para o `01-schema.sql`**, para quem subir do zero ter o mesmo banco.

## Pendências

| Item | Situação |
| --- | --- |
| Tabela de comandos (`cmd` e `cmd/ack`, RF14) | Depende do lora-bridge publicar `cmd/ack` (RF10) |
| Retenção (apagar dados antigos) | Desnecessária no volume atual (~1 milhão de linhas/mês); TimescaleDB se precisar |
| `cloud/node-red/tags.json` | Substituído pelas tabelas `no` e `canal`; o Bruno decide se remove |
| Teste V11 com hardware real (1 h) | Depende do gateway no Pi |
