-- Schema do banco de historico (RF16). Ver docs/banco-de-dados.md.
-- Os dados chegam pelo MQTT publicado pelo lora-ponte (docs/topicos-mqtt.md) e sao gravados pelo db-writer.
-- O Postgres executa os arquivos desta pasta em ordem, so na primeira subida (volume vazio).
-- Para recriar do zero: docker compose rm -sf postgres db-writer && docker volume rm gateway_postgres-data
-- Canais numerados a partir de 1, como na tela do no e no topico cmd/do/<n>.

-- Cadastro ------------------------------------------------------------------

CREATE TABLE gateway (
    id          text PRIMARY KEY,                -- 'gw1' (GATEWAY_ID)
    descricao   text,
    criado_em   timestamptz NOT NULL DEFAULT now()
);

-- O db-writer cadastra sozinho todo no que mandar telemetria (RNF11), mas como 'pendente':
-- os dados dele so passam a ser gravados depois que alguem aprovar o no pelo dashboard.
-- Assim nenhum no desconhecido entra no historico sem autorizacao. 'rejeitado' continua
-- ignorado (e nao volta a aparecer como pendente).
CREATE TABLE no (
    gateway_id  text NOT NULL REFERENCES gateway (id),
    id          text NOT NULL,                   -- nodeId: 4 digitos hex maiusculos ('1A2B'), igual a tela do no
    nome        text,
    descricao   text,
    habilitado  boolean NOT NULL DEFAULT true,
    periodo_s   integer NOT NULL DEFAULT 10,
    situacao    text NOT NULL DEFAULT 'pendente'
                CONSTRAINT no_situacao_valida CHECK (situacao IN ('pendente', 'aprovado', 'rejeitado')),
    decidido_em timestamptz,                     -- quando foi aprovado/rejeitado pela ultima vez
    visto_em    timestamptz,                     -- ultima telemetria recebida (mesmo pendente ou rejeitado)
    ultimo_rssi smallint,                        -- RSSI da ultima telemetria (dBm), para conferir antes de aprovar
    criado_em   timestamptz NOT NULL DEFAULT now(),   -- primeiro contato
    PRIMARY KEY (gateway_id, id)
);

-- Uma linha por canal de cada no: nome, unidade e escala editaveis sem firmware (RF11, RF12).
CREATE TABLE canal (
    gateway_id  text NOT NULL,
    no_id       text NOT NULL,
    canal       text NOT NULL,                   -- 'di1'..'di4', 'do1', 'do2', 'ai1', 'ai2'
    tipo        text NOT NULL CHECK (tipo IN ('di', 'do', 'ai')),
    nome        text NOT NULL,
    descricao   text,
    unidade     text,
    mv_min      integer,                         -- escala das analogicas: mv_min..mv_max
    mv_max      integer,                         --   vira eng_min..eng_max na unidade acima
    eng_min     real,
    eng_max     real,
    escrita     boolean NOT NULL DEFAULT false,  -- saida comandavel pelo dashboard (RF14): cmd/do/<n>
    PRIMARY KEY (gateway_id, no_id, canal),
    FOREIGN KEY (gateway_id, no_id) REFERENCES no (gateway_id, id) ON DELETE CASCADE
);

-- Todo no novo ganha os 8 canais com nomes padrao, para ja aparecer no dashboard.
CREATE FUNCTION cria_canais_padrao() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO canal (gateway_id, no_id, canal, tipo, nome, unidade, mv_min, mv_max, eng_min, eng_max, escrita)
    SELECT NEW.gateway_id, NEW.id, c.canal, c.tipo, c.nome, c.unidade, c.mv_min, c.mv_max, c.eng_min, c.eng_max, c.escrita
    FROM (VALUES
        ('di1', 'di', 'DI1', NULL, NULL, NULL, NULL, NULL, false),
        ('di2', 'di', 'DI2', NULL, NULL, NULL, NULL, NULL, false),
        ('di3', 'di', 'DI3', NULL, NULL, NULL, NULL, NULL, false),
        ('di4', 'di', 'DI4', NULL, NULL, NULL, NULL, NULL, false),
        ('do1', 'do', 'DO1', NULL, NULL, NULL, NULL, NULL, true),
        ('do2', 'do', 'DO2', NULL, NULL, NULL, NULL, NULL, true),
        ('ai1', 'ai', 'AI1', 'V',  0,    10000, 0,  10,  false),
        ('ai2', 'ai', 'AI2', 'V',  0,    10000, 0,  10,  false)
    ) AS c (canal, tipo, nome, unidade, mv_min, mv_max, eng_min, eng_max, escrita)
    ON CONFLICT DO NOTHING;
    RETURN NEW;
END $$;

CREATE TRIGGER no_cria_canais AFTER INSERT ON no
    FOR EACH ROW EXECUTE FUNCTION cria_canais_padrao();

-- Series temporais -----------------------------------------------------------

-- Uma linha por STATUS do no (topico telemetry). Valores brutos (mV); a escala fica em canal.
CREATE TABLE telemetria (
    ts          timestamptz NOT NULL,            -- 'ts': horario do Pi no recebimento
    gateway_id  text NOT NULL,
    no_id       text NOT NULL,
    seq         integer,                         -- sequencia do pacote
    motivo      text,                            -- periodico, mudanca_di, mudanca_ai, resposta_cmd, boot
    di1         smallint, di2 smallint, di3 smallint, di4 smallint,
    do1         smallint, do2 smallint,          -- estado real das saidas, lido no no
    ai1_mv      integer,  ai2_mv integer,        -- mV no borne (0..10000); NULL = sensor sem leitura
    rssi        smallint,                        -- dBm
    snr         real,                            -- dB
    perdidos    integer,                         -- pacotes deste no perdidos desde o anterior
    recebido_em timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (gateway_id, no_id, ts),         -- o topico e retido: descarta a mesma mensagem de novo
    FOREIGN KEY (gateway_id, no_id) REFERENCES no (gateway_id, id)
);
CREATE INDEX telemetria_ts_idx ON telemetria (ts);

-- Uma linha por mudanca de estado (online/offline) de cada no.
CREATE TABLE status_no (
    ts          timestamptz NOT NULL,
    gateway_id  text NOT NULL,
    no_id       text NOT NULL,
    online      boolean NOT NULL,
    PRIMARY KEY (gateway_id, no_id, ts),
    FOREIGN KEY (gateway_id, no_id) REFERENCES no (gateway_id, id)
);

-- Contadores do no publicados pelo lora-ponte a cada 60 s (topico diag, RF17).
CREATE TABLE diag_no (
    ts          timestamptz NOT NULL,
    gateway_id  text NOT NULL,
    no_id       text NOT NULL,
    recebidos   integer,
    perdidos    integer,
    duplicados  integer,
    rssi        smallint,
    snr         real,
    PRIMARY KEY (gateway_id, no_id, ts),
    FOREIGN KEY (gateway_id, no_id) REFERENCES no (gateway_id, id)
);

-- Resultado de cada comando de saida (topico cmd/ack): ok, falhou ou invalido (RF14, RF17).
CREATE TABLE comando_ack (
    id          bigserial PRIMARY KEY,
    ts          timestamptz NOT NULL,
    gateway_id  text NOT NULL,
    no_id       text NOT NULL,
    cmd_id      integer,                         -- 'id' enviado no cmd (opcional)
    resultado   text NOT NULL CHECK (resultado IN ('ok', 'falhou', 'invalido')),
    tentativas  smallint,
    erro        text,
    FOREIGN KEY (gateway_id, no_id) REFERENCES no (gateway_id, id)
);
CREATE INDEX comando_ack_no_ts_idx ON comando_ack (gateway_id, no_id, ts);

-- Mudancas de estado do servico lora-ponte (gateway/status, inclui o LWT do broker).
CREATE TABLE status_gateway (
    ts          timestamptz NOT NULL,
    gateway_id  text NOT NULL REFERENCES gateway (id),
    online      boolean NOT NULL,
    PRIMARY KEY (gateway_id, ts)
);

-- Mudancas da saude do enlace Pi <-> modem LoRa (gateway/enlace; ok = false e alarme).
CREATE TABLE status_enlace (
    ts          timestamptz NOT NULL,
    gateway_id  text NOT NULL REFERENCES gateway (id),
    ok          boolean NOT NULL,
    canal_ativo text,
    PRIMARY KEY (gateway_id, ts)
);

-- Funcoes auxiliares ---------------------------------------------------------

-- Valor bruto de um canal dentro de uma linha de telemetria ('ai1' -> ai1_mv).
CREATE FUNCTION bruto_canal(t telemetria, nome_canal text) RETURNS integer
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE nome_canal
        WHEN 'di1' THEN t.di1 WHEN 'di2' THEN t.di2 WHEN 'di3' THEN t.di3 WHEN 'di4' THEN t.di4
        WHEN 'do1' THEN t.do1 WHEN 'do2' THEN t.do2
        WHEN 'ai1' THEN t.ai1_mv WHEN 'ai2' THEN t.ai2_mv
    END
$$;

-- Converte o bruto para a unidade de engenharia do canal (so analogicas com escala definida).
CREATE FUNCTION valor_eng(bruto integer, c canal) RETURNS double precision
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE
        WHEN c.tipo = 'ai' AND c.mv_max > c.mv_min
            THEN c.eng_min + (bruto - c.mv_min)::double precision * (c.eng_max - c.eng_min) / (c.mv_max - c.mv_min)
        ELSE bruto
    END
$$;

-- Consultas prontas para o dashboard -------------------------------------------
-- Todas mostram so nos com situacao = 'aprovado'. Pendentes e rejeitados ficam so na
-- tela de aprovacao (que le a tabela no direto).
-- Copia identica em migracoes/001-aprovacao-de-nos.sql: mudou aqui, mude la.

-- Estado atual de cada no: cadastro + ultimo status + ultima telemetria (RF13).
CREATE VIEW v_estado_no AS
SELECT n.gateway_id,
       n.id                      AS no_id,
       n.nome,
       n.habilitado,
       coalesce(s.online, false) AS online,
       s.ts                      AS status_desde,
       t.ts                      AS ultimo_contato,
       t.motivo                  AS ultimo_motivo,
       t.rssi, t.snr,
       t.di1, t.di2, t.di3, t.di4,
       t.do1, t.do2,
       t.ai1_mv, t.ai2_mv
FROM no n
LEFT JOIN LATERAL (
    SELECT online, ts FROM status_no
    WHERE gateway_id = n.gateway_id AND no_id = n.id
    ORDER BY ts DESC LIMIT 1
) s ON true
LEFT JOIN LATERAL (
    SELECT * FROM telemetria
    WHERE gateway_id = n.gateway_id AND no_id = n.id
    ORDER BY ts DESC LIMIT 1
) t ON true
WHERE n.situacao = 'aprovado';

-- Valor atual de cada canal, com nome e unidade do cadastro (painel por no, RF11).
CREATE VIEW v_estado_canal AS
SELECT c.gateway_id, c.no_id, c.canal, c.tipo, c.nome, c.unidade, c.escrita,
       t.ts,
       bruto_canal(t, c.canal)               AS bruto,
       valor_eng(bruto_canal(t, c.canal), c) AS valor
FROM canal c
JOIN no n ON n.gateway_id = c.gateway_id AND n.id = c.no_id AND n.situacao = 'aprovado'
LEFT JOIN LATERAL (
    SELECT * FROM telemetria
    WHERE gateway_id = c.gateway_id AND no_id = c.no_id
    ORDER BY ts DESC LIMIT 1
) t ON true;

-- Historico em formato "uma linha por canal", ja convertido (tendencia, RF16).
-- Filtrar sempre por no_id e ts para nao varrer a tabela toda.
CREATE VIEW v_leitura AS
SELECT t.ts, t.gateway_id, t.no_id, c.canal, c.tipo, c.nome, c.unidade,
       bruto_canal(t, c.canal)               AS bruto,
       valor_eng(bruto_canal(t, c.canal), c) AS valor
FROM telemetria t
JOIN canal c ON c.gateway_id = t.gateway_id AND c.no_id = t.no_id
JOIN no n ON n.gateway_id = t.gateway_id AND n.id = t.no_id AND n.situacao = 'aprovado';

-- Diagnostico das ultimas 24 h por no (RF17).
CREATE VIEW v_diagnostico_no AS
SELECT n.gateway_id,
       n.id AS no_id,
       n.nome,
       (SELECT count(*) FROM telemetria t
         WHERE t.gateway_id = n.gateway_id AND t.no_id = n.id
           AND t.ts > now() - interval '24 hours')                     AS leituras_24h,
       (SELECT coalesce(sum(t.perdidos), 0) FROM telemetria t
         WHERE t.gateway_id = n.gateway_id AND t.no_id = n.id
           AND t.ts > now() - interval '24 hours')                     AS perdidos_24h,
       (SELECT round(avg(t.rssi)) FROM telemetria t
         WHERE t.gateway_id = n.gateway_id AND t.no_id = n.id
           AND t.ts > now() - interval '24 hours')                     AS rssi_medio_24h,
       (SELECT count(*) FROM status_no s
         WHERE s.gateway_id = n.gateway_id AND s.no_id = n.id
           AND NOT s.online AND s.ts > now() - interval '24 hours')    AS quedas_24h,
       (SELECT count(*) FROM telemetria t
         WHERE t.gateway_id = n.gateway_id AND t.no_id = n.id
           AND t.motivo = 'boot' AND t.ts > now() - interval '24 hours') AS reinicios_24h,
       (SELECT count(*) FROM comando_ack a
         WHERE a.gateway_id = n.gateway_id AND a.no_id = n.id
           AND a.resultado <> 'ok' AND a.ts > now() - interval '24 hours') AS comandos_sem_ack_24h
FROM no n
WHERE n.situacao = 'aprovado';
