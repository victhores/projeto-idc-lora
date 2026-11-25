"""As views da migracao 001 precisam ser identicas as do 01-schema.sql.

Quem sobe o banco do zero usa o 01-schema.sql; quem ja tinha banco usa a migracao. Se as
views divergirem, os dois bancos mostram coisas diferentes no dashboard.
"""

import re
from pathlib import Path

DB = Path(__file__).resolve().parents[2] / "db"


def views(sql: str) -> dict:
    sql = sql.replace("CREATE OR REPLACE VIEW", "CREATE VIEW")
    return {m.group(1): m.group(0) for m in re.finditer(r"CREATE VIEW (\w+) AS.*?;", sql, re.S)}


def test_views_da_migracao_iguais_as_do_schema():
    schema = views((DB / "01-schema.sql").read_text(encoding="utf-8"))
    migracao = views((DB / "migracoes" / "001-aprovacao-de-nos.sql").read_text(encoding="utf-8"))
    assert set(migracao) == set(schema)
    for nome in schema:
        assert migracao[nome] == schema[nome], f"view {nome} diferente na migracao"
