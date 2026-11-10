-- Schema do banco de historico (RF16). Ver docs/banco-de-dados.md.
-- O Postgres executa os arquivos desta pasta em ordem, so na primeira subida (volume vazio).
-- Para recriar do zero: docker compose rm -sf postgres && docker volume rm gateway_postgres-data

-- Cadastro ------------------------------------------------------------------

CREATE TABLE gateway (
    id          text PRIMARY KEY,                -- 'gw1' (GATEWAY_ID)
    descricao   text,
    criado_em   timestamptz NOT NULL DEFAULT now()
);

-- O db-writer cadastra sozinho todo no que aparecer no MQTT (RNF11). Nome e descricao
-- ficam vazios ate alguem preencher pelo dashboard (RF12).
CREATE TABLE no (
    gateway_id  text NOT NULL REFERENCES gateway (id),
    id          text NOT NULL,                   -- endereco em hex com 2 digitos ('03')
    nome        text,
    descricao   text,
    habilitado  boolean NOT NULL DEFAULT true,
    periodo_s   integer NOT NULL DEFAULT 10,
    criado_em   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (gateway_id, id)
);

-- Uma linha por canal de cada no: nome, unidade e escala editaveis sem firmware (RF11, RF12).
-- Substitui o cloud/node-red/tags.json.
CREATE TABLE canal (
    gateway_id  text NOT NULL,
    no_id       text NOT NULL,
    canal       text NOT NULL,                   -- 'di0'..'di3', 'do0', 'do1', 'ai0', 'ai1'
    tipo        text NOT NULL CHECK (tipo IN ('di', 'do', 'ai')),
    nome        text NOT NULL,
    descricao   text,
    unidade     text,
    mv_min      integer,                         -- escala das analogicas: mv_min..mv_max
    mv_max      integer,                         --   vira eng_min..eng_max na unidade acima
    eng_min     real,
    eng_max     real,
    escrita     boolean NOT NULL DEFAULT false,  -- saida comandavel pelo dashboard (RF14)
    PRIMARY KEY (gateway_id, no_id, canal),
    FOREIGN KEY (gateway_id, no_id) REFERENCES no (gateway_id, id) ON DELETE CASCADE
);

-- Todo no novo ganha os 8 canais com nomes padrao, para ja aparecer no dashboard.
CREATE FUNCTION cria_canais_padrao() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO canal (gateway_id, no_id, canal, tipo, nome, unidade, mv_min, mv_max, eng_min, eng_max, escrita)
    SELECT NEW.gateway_id, NEW.id, c.canal, c.tipo, c.nome, c.unidade, c.mv_min, c.mv_max, c.eng_min, c.eng_max, c.escrita
    FROM (VALUES
        ('di0', 'di', 'Entrada digital 0',   NULL, NULL, NULL, NULL, NULL, false),
        ('di1', 'di', 'Entrada digital 1',   NULL, NULL, NULL, NULL, NULL, false),
        ('di2', 'di', 'Entrada digital 2',   NULL, NULL, NULL, NULL, NULL, false),
        ('di3', 'di', 'Entrada digital 3',   NULL, NULL, NULL, NULL, NULL, false),
        ('do0', 'do', 'Saída digital 0',     NULL, NULL, NULL, NULL, NULL, true),
        ('do1', 'do', 'Saída digital 1',     NULL, NULL, NULL, NULL, NULL, true),
        ('ai0', 'ai', 'Entrada analógica 0', 'V',  0,    10000, 0,  10,  false),
        ('ai1', 'ai', 'Entrada analógica 1', 'V',  0,    10000, 0,  10,  false)
    ) AS c (canal, tipo, nome, unidade, mv_min, mv_max, eng_min, eng_max, escrita)
    ON CONFLICT DO NOTHING;
    RETURN NEW;
END $$;

CREATE TRIGGER no_cria_canais AFTER INSERT ON no
    FOR EACH ROW EXECUTE FUNCTION cria_canais_padrao();

-- Series temporais -----------------------------------------------------------

-- Uma linha por mensagem de telemetria. Valores brutos (mV); a escala fica em canal.
CREATE TABLE telemetria (
    ts          timestamptz NOT NULL,            -- 'ts' gerado pelo gateway
    gateway_id  text NOT NULL,
    no_id       text NOT NULL,
    seq         smallint,                        -- id da RadioHead (0-255)
    di0         smallint, di1 smallint, di2 smallint, di3 smallint,
    do0         smallint, do1 smallint,
    ai0_mv      integer,  ai1_mv integer,
    rssi        smallint,                        -- dBm
    snr         real,                            -- dB (ainda nao publicado pelo lora-bridge)
    uptime_s    integer,
    recebido_em timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (gateway_id, no_id, ts),         -- descarta repetidas no mesmo segundo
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

-- Uma linha por mudanca de estado do gateway (inclui o LWT do broker).
CREATE TABLE status_gateway (
    ts          timestamptz NOT NULL,
    gateway_id  text NOT NULL REFERENCES gateway (id),
    online      boolean NOT NULL,
    PRIMARY KEY (gateway_id, ts)
);

-- Funcoes auxiliares ---------------------------------------------------------

-- Valor bruto de um canal dentro de uma linha de telemetria ('ai0' -> ai0_mv).
CREATE FUNCTION bruto_canal(t telemetria, nome_canal text) RETURNS integer
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE nome_canal
        WHEN 'di0' THEN t.di0 WHEN 'di1' THEN t.di1 WHEN 'di2' THEN t.di2 WHEN 'di3' THEN t.di3
        WHEN 'do0' THEN t.do0 WHEN 'do1' THEN t.do1
        WHEN 'ai0' THEN t.ai0_mv WHEN 'ai1' THEN t.ai1_mv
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

-- Estado atual de cada no: cadastro + ultimo status + ultima telemetria (RF13).
CREATE VIEW v_estado_no AS
SELECT n.gateway_id,
       n.id                      AS no_id,
       n.nome,
       n.habilitado,
       coalesce(s.online, false) AS online,
       s.ts                      AS status_desde,
       t.ts                      AS ultimo_contato,
       t.rssi, t.snr, t.uptime_s,
       t.di0, t.di1, t.di2, t.di3,
       t.do0, t.do1,
       t.ai0_mv, t.ai1_mv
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
) t ON true;

-- Valor atual de cada canal, com nome e unidade do cadastro (painel por no, RF11).
CREATE VIEW v_estado_canal AS
SELECT c.gateway_id, c.no_id, c.canal, c.tipo, c.nome, c.unidade, c.escrita,
       t.ts,
       bruto_canal(t, c.canal)             AS bruto,
       valor_eng(bruto_canal(t, c.canal), c) AS valor
FROM canal c
LEFT JOIN LATERAL (
    SELECT * FROM telemetria
    WHERE gateway_id = c.gateway_id AND no_id = c.no_id
    ORDER BY ts DESC LIMIT 1
) t ON true;

-- Historico em formato "uma linha por canal", ja convertido (tendencia, RF16).
-- Filtrar sempre por no_id e ts para nao varrer a tabela toda.
CREATE VIEW v_leitura AS
SELECT t.ts, t.gateway_id, t.no_id, c.canal, c.tipo, c.nome, c.unidade,
       bruto_canal(t, c.canal)             AS bruto,
       valor_eng(bruto_canal(t, c.canal), c) AS valor
FROM telemetria t
JOIN canal c ON c.gateway_id = t.gateway_id AND c.no_id = t.no_id;

-- Diagnostico das ultimas 24 h por no (RF17).
CREATE VIEW v_diagnostico_no AS
SELECT n.gateway_id,
       n.id AS no_id,
       n.nome,
       (SELECT count(*) FROM telemetria t
         WHERE t.gateway_id = n.gateway_id AND t.no_id = n.id
           AND t.ts > now() - interval '24 hours')                     AS leituras_24h,
       (SELECT round(avg(t.rssi)) FROM telemetria t
         WHERE t.gateway_id = n.gateway_id AND t.no_id = n.id
           AND t.ts > now() - interval '24 hours')                     AS rssi_medio_24h,
       (SELECT count(*) FROM status_no s
         WHERE s.gateway_id = n.gateway_id AND s.no_id = n.id
           AND NOT s.online AND s.ts > now() - interval '24 hours')    AS quedas_24h,
       (SELECT count(*) FROM (
            SELECT t.uptime_s < lag(t.uptime_s) OVER (ORDER BY t.ts) AS reiniciou
            FROM telemetria t
            WHERE t.gateway_id = n.gateway_id AND t.no_id = n.id
              AND t.ts > now() - interval '24 hours') x
         WHERE reiniciou)                                               AS reinicios_24h
FROM no n;
