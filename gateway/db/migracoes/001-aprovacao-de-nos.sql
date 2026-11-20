-- Migracao 001: aprovacao de nos (para banco que ja existia antes desta mudanca).
-- Banco novo (volume vazio) NAO precisa: o 01-schema.sql e o 03-usuario-dashboard.sh ja trazem tudo.
--
-- Aplicar no Pi, dentro de gateway/ (pode rodar mais de uma vez, nao faz mal):
--   docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < db/migracoes/001-aprovacao-de-nos.sql
--
-- O que muda:
--   - no.situacao ('pendente' | 'aprovado' | 'rejeitado'), decidido_em, visto_em, ultimo_rssi
--   - os nos que ja existiam ficam 'pendente': aprove os seus pela tela "Aprovação de nós"
--   - as views do dashboard so mostram nos aprovados
--   - o usuario dashboard deixa de editar cadastro e passa a poder so aprovar/rejeitar

BEGIN;

ALTER TABLE no ADD COLUMN IF NOT EXISTS situacao    text NOT NULL DEFAULT 'pendente';
ALTER TABLE no ADD COLUMN IF NOT EXISTS decidido_em timestamptz;
ALTER TABLE no ADD COLUMN IF NOT EXISTS visto_em    timestamptz;
ALTER TABLE no ADD COLUMN IF NOT EXISTS ultimo_rssi smallint;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'no_situacao_valida') THEN
        ALTER TABLE no ADD CONSTRAINT no_situacao_valida
            CHECK (situacao IN ('pendente', 'aprovado', 'rejeitado'));
    END IF;
END $$;

-- Views: copia identica das de 01-schema.sql (o teste test_migracao.py confere)

-- Estado atual de cada no: cadastro + ultimo status + ultima telemetria (RF13).
CREATE OR REPLACE VIEW v_estado_no AS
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
CREATE OR REPLACE VIEW v_estado_canal AS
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
CREATE OR REPLACE VIEW v_leitura AS
SELECT t.ts, t.gateway_id, t.no_id, c.canal, c.tipo, c.nome, c.unidade,
       bruto_canal(t, c.canal)               AS bruto,
       valor_eng(bruto_canal(t, c.canal), c) AS valor
FROM telemetria t
JOIN canal c ON c.gateway_id = t.gateway_id AND c.no_id = t.no_id
JOIN no n ON n.gateway_id = t.gateway_id AND n.id = t.no_id AND n.situacao = 'aprovado';

-- Diagnostico das ultimas 24 h por no (RF17).
CREATE OR REPLACE VIEW v_diagnostico_no AS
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

-- Permissoes do dashboard: so aprovar/rejeitar (REVOKE na tabela tira tambem as de coluna)
REVOKE UPDATE ON no, canal FROM dashboard;
GRANT UPDATE (situacao, decidido_em) ON no TO dashboard;

COMMIT;
