"""Load hand-written SQL from core/sql/ as a RunSQL operation (forward file + <name>_reverse.sql)."""
from pathlib import Path

from django.db import migrations

SQL_DIR = Path(__file__).resolve().parent / 'sql'


def run_sql_file(name):
    # (sql, None) keeps Django from splitting the script, so $$ function bodies stay intact.
    return migrations.RunSQL(
        [((SQL_DIR / f'{name}.sql').read_text(), None)],
        [((SQL_DIR / f'{name}_reverse.sql').read_text(), None)],
    )
