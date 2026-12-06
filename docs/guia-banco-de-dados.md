# Guia do banco de dados: entender e saber mexer

Roteiro de estudo da parte de banco, do básico ao que se faz no dia a dia. Cada etapa tem um
"experimente" para rodar no banco do projeto. Referência rápida das tabelas e views em
[`banco-de-dados.md`](banco-de-dados.md).

## 0. O caminho de um dado, em 1 minuto

1. O nó LoRa mede as entradas e transmite. O modem do gateway repassa ao Pi, e o serviço
   **`lora-ponte`** publica um JSON no MQTT (`idc/gw1/node/1A2B/telemetry`).
2. O **db-writer** (Python) está inscrito nesse tópico. Ele recebe o JSON, confere, e faz um `INSERT`
   na tabela `telemetria`.
3. Se o nó for novo, o db-writer cadastra antes em `no` como **pendente**, e um **gatilho** do banco
   cria os 8 canais dele em `canal`. Enquanto ninguém aprovar o nó no dashboard, os dados dele não
   são gravados.
4. O **Node-RED** pergunta ao banco a cada poucos segundos (`SELECT` nas **views**) e desenha as telas
   do FlowFuse Dashboard.

Você é dono dos passos 2 e 3 e das views do passo 4. O formato das mensagens do passo 1 está em
[`topicos-mqtt.md`](topicos-mqtt.md).

## 1. Subir tudo e gerar dados sem placas

```bash
cd gateway
cp .env.example .env            # só na primeira vez; preencher as senhas
# só na primeira vez: criar mosquitto/passwd com bridge, nodered e dbwriter (gateway/mosquitto/README.md)
docker compose up -d                                   # Mosquitto, Node-RED, PostgreSQL, db-writer
```

Os dados vêm do **simulador do `lora-ponte`**, que imita o modem e nós virtuais com as mesmas regras
do firmware. Prepare uma vez:

```bash
cd gateway/lora-ponte
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

Depois, em **dois terminais** (os dois ficam rodando; pare com Ctrl+C):

```bash
# terminal A: o serviço lora-ponte, publicando no Mosquitto
cd gateway/lora-ponte
GATEWAY_ID=gw1 MQTT_HOST=localhost MQTT_USER=bridge MQTT_PASSWORD=<senha do bridge> \
LORA_CANAIS=udp:127.0.0.1:1700 .venv/bin/python -m lora_ponte

# terminal B: modem falso com 3 nós virtuais (ids 1111, 1222, 1333)
cd gateway/lora-ponte
.venv/bin/python -m lora_ponte.simulador --udp 127.0.0.1:1700 --nos 3
```

Opções úteis do simulador: `--perda 0.2` (20 % dos pacotes perdidos), `--periodo-di 5` (DI muda a
cada ~5 s). O nó `1111` já vem cadastrado como "Bancada 1" pelo `02-exemplo.sql`.

**Aprove os nós antes de seguir.** Todo nó, inclusive o `1111` e os do simulador, entra como `pendente`, e
nada dele é gravado até ser aprovado (seção 8). Sem isso, os "Experimente" abaixo voltam vazios. Aprove
na página *Aprovação de nós* do dashboard, ou pelo SQL:

```sql
UPDATE no SET situacao = 'aprovado', decidido_em = now() WHERE id IN ('1111', '1222', '1333');
```

Para entrar no banco:

```bash
cd gateway
docker compose exec postgres psql -U idc -d historico
```

Dentro do `psql` (o prompt vira `historico=#`):

| Comando | Faz |
| --- | --- |
| `\dt` | lista as tabelas |
| `\dv` | lista as views |
| `\d telemetria` | mostra colunas, chave e índices de uma tabela |
| `\d+ v_estado_no` | mostra a definição de uma view |
| `\x` | liga/desliga a exibição vertical (bom para linhas largas) |
| `\q` | sai |

Prefere interface gráfica? O **DBeaver** (grátis) conecta em `localhost:5432`, banco `historico`,
usuário `idc`, e desenha o diagrama das tabelas sozinho.

**Experimente:** rode `\dt`, depois `\d canal` e encontre a chave primária e a chave estrangeira.

## 2. Tabela, linha, coluna e tipo

Uma **tabela** guarda um tipo de coisa; cada **linha** é uma ocorrência; cada **coluna** tem um
**tipo** fixo. Em `telemetria`, cada linha é um STATUS que um nó mandou.

| Tipo | Usamos em | Por quê |
| --- | --- | --- |
| `text` | ids, nomes, motivo | tamanho livre |
| `smallint` | DI/DO (0/1), RSSI | cabe em 2 bytes |
| `integer` | mV, seq, perdidos | valores maiores |
| `real` / `double precision` | SNR, escala | números com vírgula |
| `boolean` | online, ok, habilitado | verdadeiro/falso |
| `timestamptz` | horários | data e hora **com fuso**: o instante exato |

**Experimente:**

```sql
SELECT ts, no_id, motivo, ai1_mv, rssi FROM telemetria ORDER BY ts DESC LIMIT 5;
SELECT no_id, count(*) FROM telemetria GROUP BY no_id;
SELECT motivo, count(*) FROM telemetria GROUP BY motivo;
SELECT ts AT TIME ZONE 'America/Sao_Paulo' AS hora_local, ai1_mv FROM telemetria ORDER BY ts DESC LIMIT 3;
```

## 3. Chave primária: o que torna uma linha única

A **chave primária (PK)** diz o que identifica uma linha. Pode ter mais de uma coluna (chave composta).

| Tabela | PK | Significa |
| --- | --- | --- |
| `no` | `(gateway_id, id)` | o nó `1A2B` do gw1 é diferente do nó `1A2B` de um gw2 |
| `canal` | `(gateway_id, no_id, canal)` | cada nó tem um `ai1`, um `di1`… |
| `telemetria` | `(gateway_id, no_id, ts)` | um nó não tem duas leituras no mesmo instante |

A PK da telemetria é o que **impede duplicados**. O `lora-ponte` publica a telemetria como mensagem
**retida**: o broker guarda a última e entrega de novo sempre que o db-writer reconecta. O
`INSERT ... ON CONFLICT DO NOTHING` simplesmente ignora a repetida.

**Experimente** (vai dar erro de propósito, e é isso que queremos ver):

```sql
INSERT INTO no (gateway_id, id) VALUES ('gw1', '1111');
-- ERROR: duplicate key value violates unique constraint "no_pkey"
```

## 4. Chave estrangeira: o relacionamento

A **chave estrangeira (FK)** obriga uma coluna a apontar para algo que existe em outra tabela.
`telemetria (gateway_id, no_id)` aponta para `no (gateway_id, id)`: não existe leitura de nó que
não esteja cadastrado.

```
gateway 1 ──< N no 1 ──< 8 canal
                   1 ──< N telemetria
                   1 ──< N status_no, diag_no, comando_ack
```

Por isso o db-writer cadastra o nó **antes** de gravar a leitura, na mesma transação. Com a aprovação de
nós, a primeira telemetria de um nó novo só cadastra o nó como `pendente`: a leitura é descartada, e as
seguintes só são gravadas depois que o nó for aprovado.

**Experimente:**

```sql
INSERT INTO telemetria (ts, gateway_id, no_id) VALUES (now(), 'gw1', 'FFFF');
-- ERROR: ... violates foreign key constraint
```

E o **JOIN**, que é como se "segue" a relação numa consulta:

```sql
SELECT n.id, n.nome, c.canal, c.nome AS nome_canal
FROM no n
JOIN canal c ON c.gateway_id = n.gateway_id AND c.no_id = n.id
WHERE n.id = '1111';
```

## 5. Gatilho (trigger): o banco reagindo sozinho

Um **gatilho** roda uma função quando algo acontece numa tabela. O nosso, `no_cria_canais`, roda
depois de cada `INSERT` em `no` e cria os 8 canais com nomes padrão (DI1…DI4, DO1, DO2, AI1, AI2).
Assim um nó novo já aparece no dashboard, para aprovação, sem ninguém cadastrar nada (RNF11).

**Experimente** (dentro de uma transação, para desfazer no final):

```sql
BEGIN;
INSERT INTO no (gateway_id, id) VALUES ('gw1', '0A0A');
SELECT canal, nome, unidade FROM canal WHERE no_id = '0A0A';   -- 8 linhas criadas pelo gatilho
ROLLBACK;                                                       -- desfaz tudo
```

`BEGIN ... ROLLBACK` é a forma segura de testar qualquer alteração: nada fica gravado.

## 6. Função: lógica reaproveitável

Duas funções simples ficam no banco para não repetir a mesma conta em todo lugar:

- `bruto_canal(t, 'ai1')`: dada uma linha de telemetria, devolve o valor do canal pedido.
- `valor_eng(bruto, c)`: converte mV para a unidade do canal. Ex.: escala 0–10000 mV → 0–100 %,
  então 6595 mV vira 65,95 %.

**Experimente:**

```sql
SELECT c.canal, c.mv_min, c.mv_max, c.eng_min, c.eng_max, valor_eng(6595, c) AS convertido, c.unidade
FROM canal c WHERE no_id = '1111' AND canal = 'ai1';
```

## 7. View: a consulta pronta que o dashboard usa

Uma **view** é uma consulta salva com nome; para quem consulta, ela parece uma tabela. O dashboard
não sabe nada de JOIN nem de escala: ele faz `SELECT * FROM v_estado_canal WHERE no_id = '1111'` e
recebe tudo pronto.

| View | Responde |
| --- | --- |
| `v_estado_no` | como está cada nó agora? |
| `v_estado_canal` | quanto vale cada canal agora, com nome e unidade? |
| `v_leitura` | como cada canal variou no tempo, já convertido? |
| `v_diagnostico_no` | quantos perdidos, quedas, reinícios e comandos sem ACK nas últimas 24 h? |

**Experimente:**

```sql
SELECT * FROM v_estado_no;
SELECT canal, nome, valor, unidade FROM v_estado_canal WHERE no_id = '1111' ORDER BY canal;
SELECT ts, nome, round(valor::numeric, 1), unidade FROM v_leitura
WHERE no_id = '1111' AND tipo = 'ai' AND ts > now() - interval '10 minutes' ORDER BY ts DESC LIMIT 6;
SELECT * FROM v_diagnostico_no;
```

Agora mude a escala e veja o histórico inteiro "mudar de unidade" sem tocar em nenhuma leitura:

```sql
BEGIN;
UPDATE canal SET unidade = 'L', eng_max = 2000 WHERE no_id = '1111' AND canal = 'ai1';
SELECT ts, nome, round(valor::numeric) AS litros FROM v_leitura
WHERE no_id = '1111' AND canal = 'ai1' ORDER BY ts DESC LIMIT 3;
ROLLBACK;
```

É por isso que gravamos o valor bruto (mV): a escala pode mudar e o histórico continua certo.

## 8. Usuários e permissões (segurança)

O Node-RED não usa o usuário administrador. Ele usa `dashboard`, que **lê tudo** mas **só pode
aprovar ou rejeitar nós** (colunas `situacao` e `decidido_em` de `no`). Se alguém invadir o
dashboard, não consegue apagar o histórico nem mexer no cadastro.

**Experimente** (sair do psql e entrar como `dashboard`; senha `DASHBOARD_DB_PASSWORD` do `.env`):

```bash
docker compose exec postgres psql -h localhost -U dashboard -d historico
```

```sql
UPDATE no SET situacao = 'aprovado', decidido_em = now() WHERE id = '1111'; -- permitido
UPDATE canal SET nome = 'Bomba' WHERE no_id = '1111' AND canal = 'di3';    -- ERROR: permission denied
DELETE FROM telemetria;                                                     -- ERROR: permission denied
```

As permissões estão em `gateway/db/03-usuario-dashboard.sh` (`GRANT`).

## 9. Como o db-writer grava (o processo)

Há um desenho em BPMN em [`modelos/gravacao-db-writer.bpmn`](modelos/gravacao-db-writer.bpmn) (abra no
Camunda Modeler), mas ele é **anterior à aprovação de nós**. O resumo abaixo é o processo atual
(`gateway/db-writer/src/db_writer/main.py`):

1. Lê o tópico para saber gateway, nó e tipo de mensagem.
2. Ignora JSON inválido (registra aviso no log) e tópicos que não são gravados (ex.: `cmd`).
3. Numa **transação**: cadastra o gateway se for novo e, se a mensagem for telemetria de um nó novo,
   cadastra o nó como `pendente`. Toda telemetria (mesmo de nó pendente ou rejeitado) atualiza
   `visto_em` e `ultimo_rssi`. Se o nó não estiver `aprovado`, para aqui (não grava nada dele).
   Senão, grava conforme o tópico:

| Tópico | Tabela |
| --- | --- |
| `node/<id>/telemetry` | `telemetria` |
| `node/<id>/status` | `status_no` (só se mudou) |
| `node/<id>/diag` | `diag_no` |
| `node/<id>/cmd/ack` | `comando_ack` |
| `gateway/status` | `status_gateway` (só se mudou) |
| `gateway/enlace` | `status_enlace` (só se mudou) |

4. Se o banco cair, reconecta e tenta mais uma vez.

**Experimente:**

- `docker compose logs -f db-writer` enquanto o simulador roda.
- Mande um comando para uma saída e veja a confirmação chegar ao banco:
  ```bash
  docker compose exec mosquitto mosquitto_pub -u bridge -P <senha> -t idc/gw1/node/1111/cmd -m '{"do": [1, null], "id": 7}'
  ```
  ```sql
  SELECT * FROM comando_ack ORDER BY ts DESC LIMIT 1;                     -- resultado ok
  SELECT ts, motivo, do1 FROM telemetria WHERE no_id = '1111' AND motivo = 'resposta_cmd';
  ```
- Pare o PostgreSQL (`docker compose stop postgres`), veja os erros no log, suba de novo e veja o
  db-writer voltar sozinho.

## 10. Receitas do dia a dia

**Adicionar uma coluna** (ex.: localização do nó):

```sql
ALTER TABLE no ADD COLUMN local text;
-- O usuário dashboard só aprova/rejeita (situacao, decidido_em). Dar UPDATE em outra coluna é
-- mudar essa regra: combine antes.
```

Depois: pôr a mudança numa migração idempotente em `gateway/db/migracoes/` (o banco do Pi já existe) e
copiá-la para `gateway/db/01-schema.sql`,
atualizar `docs/banco-de-dados.md` e avisar o Bruno.

**O `lora-ponte` passou a publicar um campo novo?** Acrescente a coluna na tabela, o campo em
`gateway/db-writer/src/db_writer/rows.py` e no `INSERT` de `main.py`, e um teste em
`gateway/db-writer/tests/test_rows.py` com o exemplo do `topicos-mqtt.md`.

**Criar uma view nova para o Bruno** (ex.: média por hora nas últimas 24 h):

```sql
CREATE VIEW v_media_hora AS
SELECT date_trunc('hour', ts) AS hora, no_id, canal, nome, unidade, avg(valor) AS media
FROM v_leitura
WHERE ts > now() - interval '24 hours'
GROUP BY 1, 2, 3, 4, 5;
GRANT SELECT ON v_media_hora TO dashboard;
```

**Mudar uma view existente** sem quebrar quem usa: `CREATE OR REPLACE VIEW` com as mesmas colunas
(pode acrescentar no final, não pode remover nem renomear).

**Cópia de segurança e restauração:**

```bash
docker compose exec -T postgres pg_dump -U idc --clean --if-exists historico > backup.sql
docker compose exec -T postgres psql -U idc -d historico < backup.sql
```

**Recriar o banco do zero** (apaga tudo e roda os arquivos de `gateway/db/` de novo):

```bash
docker compose rm -sf postgres db-writer
docker volume rm gateway_postgres-data
docker compose up -d postgres db-writer
```

## 11. Como testar e o que mostrar na apresentação

| Teste | Como | Esperado |
| --- | --- | --- |
| Testes do db-writer | CI a cada push, ou `pip install -e "gateway/db-writer[dev]" && pytest gateway/db-writer` (Python 3.10+) | 26 aprovados |
| Gravação | simulador 1 min; `SELECT no_id, count(*) FROM telemetria GROUP BY no_id` | cerca de 6 linhas ou mais por nó por minuto |
| Nó novo | simulador com `--nos 4` | nó `1444` e 8 canais aparecem sozinhos, como `pendente` (só gravam depois de aprovar) |
| Reinícios | reiniciar o simulador; `SELECT * FROM v_diagnostico_no` | reinício contado (`motivo = boot`) |
| Comandos | seção 9 | `comando_ack` com `ok` e `do1 = 1` na telemetria |
| Perdas | simulador com `--perda 0.2` | `perdidos_24h` subindo |
| Lacunas (V11) | consulta de lacunas em `banco-de-dados.md` depois de 1 h | só nos períodos offline |
| Permissões | seção 8 | `DELETE` negado |

Guarde prints em `docs/evidencias/`. Para a arguição, o roteiro e as perguntas prováveis estão no
PDF `docs/apresentacao/banco-de-dados-lucas.pdf`.
