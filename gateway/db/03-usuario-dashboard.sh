#!/bin/bash
# Cria o usuario que o Node-RED usa: le tudo, mas so pode aprovar ou rejeitar nos (RNF10).
# Nao edita cadastro (nome, unidade, escala): isso nao fica na mao de quem usa o dashboard.
# A senha vem do gateway/.env (DASHBOARD_DB_PASSWORD), por isso este passo e um script e nao SQL.
# Banco ja existente: as mesmas permissoes sao aplicadas por migracoes/001-aprovacao-de-nos.sql.
set -euo pipefail

psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v senha="$DASHBOARD_DB_PASSWORD" <<'SQL'
CREATE ROLE dashboard LOGIN PASSWORD :'senha';
GRANT SELECT ON ALL TABLES IN SCHEMA public TO dashboard;
GRANT UPDATE (situacao, decidido_em) ON no TO dashboard;
SQL
