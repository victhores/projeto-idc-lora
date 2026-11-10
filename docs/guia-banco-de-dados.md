# Guia do banco de dados: entender e saber mexer

Roteiro de estudo da parte de banco, do básico ao que se faz no dia a dia. Cada etapa tem um
"experimente" para rodar no banco do projeto. Referência rápida das tabelas e views em
[`banco-de-dados.md`](banco-de-dados.md).

## 0. O caminho de um dado, em 1 minuto

1. O nó LoRa mede as entradas e transmite. O gateway publica um JSON no MQTT
   (`idc/gw1/node/03/telemetry`).
2. O **db-writer** (Python) está inscrito nesse tópico. Ele recebe o JSON, confere, e faz um `INSERT`
   na tabela `telemetria`.
3. Se o nó for novo, o db-writer cadastra antes em `no`, e um **gatilho** do banco cria os 8 canais
   dele em `canal`.
4. O **Node-RED** pergunta ao banco a cada poucos segundos (`SELECT` nas **views**) e desenha as telas
   do FlowFuse Dashboard.

Você é dono dos passos 2 e 3 e das views do passo 4.

## 1. Subir e entrar no banco

```bash
cd gateway
docker compose up -d postgres db-writer mosquitto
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

Para ter dados, deixe o simulador rodando em outro terminal:

```bash
cd gateway/simulador
set -a; source ../.env; set +a
.venv/bin/python simular_nos.py --nos 03,04
```

## 2. Tabela, linha, coluna e tipo

Uma **tabela** guarda um tipo de coisa; cada **linha** é uma ocorrência; cada **coluna** tem um
**tipo** fixo. Em `telemetria`, cada linha é uma mensagem de um nó.

| Tipo | Usamos em | Por quê |
| --- | --- | --- |
| `text` | ids, nomes | tamanho livre |
| `smallint` | DI/DO (0/1), RSSI, seq | cabe em 2 bytes |
| `integer` | mV, uptime | valores maiores |
| `real` / `double precision` | SNR, escala | números com vírgula |
| `boolean` | online, habilitado | verdadeiro/falso |
| `timestamptz` | horários | data e hora **com fuso**; gravamos em UTC |

**Experimente:**

```sql
SELECT ts, no_id, ai0_mv, rssi FROM telemetria ORDER BY ts DESC LIMIT 5;
SELECT no_id, count(*) FROM telemetria GROUP BY no_id;
SELECT ts AT TIME ZONE 'America/Sao_Paulo' AS hora_local, ai0_mv FROM telemetria ORDER BY ts DESC LIMIT 3;
```

## 3. Chave primária: o que torna uma linha única

A **chave primária (PK)** diz o que identifica uma linha. Pode ter mais de uma coluna (chave composta).

| Tabela | PK | Significa |
| --- | --- | --- |
| `no` | `(gateway_id, id)` | o nó 03 do gw1 é diferente do nó 03 de um gw2 |
| `canal` | `(gateway_id, no_id, canal)` | cada nó tem um `ai0`, um `di0`… |
| `telemetria` | `(gateway_id, no_id, ts)` | um nó não tem duas leituras no mesmo segundo |

A PK da telemetria é o que **impede duplicados**: se a mesma mensagem chegar duas vezes, o
`INSERT ... ON CONFLICT DO NOTHING` do db-writer simplesmente ignora a segunda.

**Experimente** (vai dar erro de propósito, e é isso que queremos ver):

```sql
INSERT INTO no (gateway_id, id) VALUES ('gw1', '03');
-- ERROR: duplicate key value violates unique constraint "no_pkey"
```

## 4. Chave estrangeira: o relacionamento

A **chave estrangeira (FK)** obriga uma coluna a apontar para algo que existe em outra tabela.
`telemetria (gateway_id, no_id)` aponta para `no (gateway_id, id)`: não existe leitura de nó que
não esteja cadastrado.

```
gateway 1 ──< N no 1 ──< N canal
                   1 ──< N telemetria
                   1 ──< N status_no
```

Por isso o db-writer cadastra o nó **antes** de gravar a leitura, na mesma transação.

**Experimente:**

```sql
INSERT INTO telemetria (ts, gateway_id, no_id) VALUES (now(), 'gw1', '99');
-- ERROR: ... violates foreign key constraint
```

E o **JOIN**, que é como se "segue" a relação numa consulta:

```sql
SELECT n.id, n.nome, c.canal, c.nome AS nome_canal
FROM no n
JOIN canal c ON c.gateway_id = n.gateway_id AND c.no_id = n.id
WHERE n.id = '03';
```

## 5. Gatilho (trigger): o banco reagindo sozinho

Um **gatilho** roda uma função quando algo acontece numa tabela. O nosso, `no_cria_canais`, roda
depois de cada `INSERT` em `no` e cria os 8 canais com nomes padrão. Assim um nó novo já aparece no
dashboard sem ninguém cadastrar nada (RNF11).

**Experimente** (dentro de uma transação, para desfazer no final):

```sql
BEGIN;
INSERT INTO no (gateway_id, id) VALUES ('gw1', '0a');
SELECT canal, nome, unidade FROM canal WHERE no_id = '0a';   -- 8 linhas criadas pelo gatilho
ROLLBACK;                                                     -- desfaz tudo
```

`BEGIN ... ROLLBACK` é a forma segura de testar qualquer alteração: nada fica gravado.

## 6. Função: lógica reaproveitável

Duas funções simples ficam no banco para não repetir a mesma conta em todo lugar:

- `bruto_canal(t, 'ai0')`: dada uma linha de telemetria, devolve o valor do canal pedido.
- `valor_eng(bruto, c)`: converte mV para a unidade do canal. Ex.: escala 0–10000 mV → 0–100 %,
  então 6595 mV vira 65,95 %.

**Experimente:**

```sql
SELECT c.canal, c.mv_min, c.mv_max, c.eng_min, c.eng_max, valor_eng(6595, c) AS convertido, c.unidade
FROM canal c WHERE no_id = '03' AND canal = 'ai0';
```

## 7. View: a consulta pronta que o dashboard usa

Uma **view** é uma consulta salva com nome; para quem consulta, ela parece uma tabela. O dashboard
não sabe nada de JOIN nem de escala: ele faz `SELECT * FROM v_estado_canal WHERE no_id = '03'` e
recebe tudo pronto.

| View | Responde |
| --- | --- |
| `v_estado_no` | como está cada nó agora? |
| `v_estado_canal` | quanto vale cada canal agora, com nome e unidade? |
| `v_leitura` | como cada canal variou no tempo, já convertido? |
| `v_diagnostico_no` | quantas quedas e reinícios nas últimas 24 h? |

**Experimente:**

```sql
SELECT * FROM v_estado_no;
SELECT canal, nome, valor, unidade FROM v_estado_canal WHERE no_id = '03' ORDER BY canal;
SELECT ts, nome, round(valor::numeric, 1), unidade FROM v_leitura
WHERE no_id = '03' AND tipo = 'ai' AND ts > now() - interval '10 minutes' ORDER BY ts DESC LIMIT 6;
```

Agora mude a escala e veja o histórico inteiro "mudar de unidade" sem tocar em nenhuma leitura:

```sql
BEGIN;
UPDATE canal SET unidade = 'L', eng_max = 2000 WHERE no_id = '03' AND canal = 'ai0';
SELECT ts, nome, round(valor::numeric) AS litros FROM v_leitura
WHERE no_id = '03' AND canal = 'ai0' ORDER BY ts DESC LIMIT 3;
ROLLBACK;
```

É por isso que gravamos o valor bruto (mV): o cadastro é editável (RF12) e o histórico continua certo.

## 8. Usuários e permissões (segurança)

O Node-RED não usa o usuário administrador. Ele usa `dashboard`, que **lê tudo** mas **só altera
nome, descrição, unidade e escala** do cadastro. Se alguém invadir o dashboard, não consegue apagar
o histórico.

**Experimente** (sair do psql e entrar como `dashboard`; senha `DASHBOARD_DB_PASSWORD` do `.env`):

```bash
docker compose exec postgres psql -h localhost -U dashboard -d historico
```

```sql
UPDATE canal SET nome = 'Bomba' WHERE no_id = '03' AND canal = 'di2';   -- permitido
DELETE FROM telemetria;                                                  -- ERROR: permission denied
```

As permissões estão em `gateway/db/03-usuario-dashboard.sh` (`GRANT`).

## 9. Como o db-writer grava (o processo)

O fluxo está desenhado em BPMN em [`modelos/gravacao-db-writer.bpmn`](modelos/gravacao-db-writer.bpmn)
(abra no Camunda Modeler). Resumo:

1. Lê o tópico para saber gateway, nó e tipo.
2. Ignora JSON inválido (registra aviso no log) e mensagens que não são telemetria nem status.
3. Numa **transação**: cadastra gateway e nó se forem novos, depois grava a leitura ou o status.
4. Status só é gravado se for diferente do último (o broker reenvia o status retido a cada reconexão).
5. Se o banco cair, reconecta e tenta mais uma vez.

**Experimente:** `docker compose logs -f db-writer` enquanto o simulador roda; depois pare o
PostgreSQL (`docker compose stop postgres`), veja os erros, suba de novo e veja o db-writer voltar.

## 10. Receitas do dia a dia

**Adicionar uma coluna** (ex.: localização do nó):

```sql
ALTER TABLE no ADD COLUMN local text;
GRANT UPDATE (local) ON no TO dashboard;    -- se o dashboard for editar
```

Depois: copiar a mudança para `gateway/db/01-schema.sql` (e o `GRANT` para o `03-usuario-dashboard.sh`),
atualizar `docs/banco-de-dados.md` e avisar o Bruno.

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
docker compose exec postgres pg_dump -U idc historico > backup.sql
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
| Testes do db-writer | `pip install -e "gateway/db-writer[dev]" && pytest gateway/db-writer` (Python 3.10+) ou pelo CI | 10 aprovados |
| Gravação | simulador 1 min; `SELECT no_id, count(*) FROM telemetria GROUP BY no_id` | ~6 linhas por nó por minuto |
| Nó novo | simulador com `--nos 0a` | nó `0a` e 8 canais aparecem sozinhos |
| Quedas | simulador com `--prob-queda 0.2`; `SELECT * FROM v_diagnostico_no` | quedas e reinícios contados |
| Lacunas (V11) | consulta de lacunas em `banco-de-dados.md` depois de 1 h | só nos períodos offline |
| Permissões | seção 8 | `DELETE` negado |

Guarde prints em `docs/evidencias/`. Para a arguição, o roteiro e as perguntas prováveis estão no
PDF `docs/apresentacao/banco-de-dados-lucas.pdf`.
