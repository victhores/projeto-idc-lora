#!/bin/bash
# Cria o usuario que o Node-RED usa: le tudo, mas so altera o cadastro (RF12). RNF10.
# A senha vem do gateway/.env (DASHBOARD_DB_PASSWORD), por isso este passo e um script e nao SQL.
set -euo pipefail

psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v senha="$DASHBOARD_DB_PASSWORD" <<'SQL'
CREATE ROLE dashboard LOGIN PASSWORD :'senha';
GRANT SELECT ON ALL TABLES IN SCHEMA public TO dashboard;
GRANT UPDATE (nome, descricao, habilitado, periodo_s) ON no TO dashboard;
GRANT UPDATE (nome, descricao, unidade, mv_min, mv_max, eng_min, eng_max, escrita) ON canal TO dashboard;
SQL
