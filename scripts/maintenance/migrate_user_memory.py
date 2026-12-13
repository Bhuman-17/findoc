"""Generate the additive private-memory migration. --apply is local-only."""
import argparse
from pathlib import Path
import sys
import re
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))


def migration_sql():
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable,CreateIndex
    from app.db.models import UserMemory
    from app.db.row_security import policy_statements
    dialect=postgresql.dialect()
    statements=[str(CreateTable(UserMemory.__table__,if_not_exists=True).compile(dialect=dialect))]
    statements += [str(CreateIndex(i,if_not_exists=True).compile(dialect=dialect)) for i in UserMemory.__table__.indexes]
    statements += policy_statements({'findoc_user_memory'})
    statements += ['GRANT SELECT, INSERT, UPDATE, DELETE ON public.findoc_user_memory TO findoc_app',
                   'GRANT USAGE, SELECT ON SEQUENCE public.findoc_user_memory_id_seq TO findoc_app']
    return '-- Additive migration: no business rows, owners or passwords are changed.\nBEGIN;\n'+';\n'.join(s.strip() for s in statements)+';\nCOMMIT;\n'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    out=ROOT/'database/migrations/20261116_user_memory.sql';out.parent.mkdir(parents=True,exist_ok=True)
    sql=migration_sql();out.write_text('\n'.join(line.rstrip() for line in sql.splitlines())+'\n',encoding='utf-8')
    if args.apply:
        from app.core.settings import settings
        from app.db.session import engine
        from sqlalchemy import text
        if settings.db_host not in ('localhost','127.0.0.1') or settings.db_port!=9000:
            raise SystemExit('This task permits migration execution only on local PostgreSQL port 9000; no remote SQL executed')
        with engine.begin() as connection:
            for statement in sql.split(';'):
                statement=re.sub(r'^\s*--[^\n]*\n','',statement).strip()
                if statement and statement not in ('BEGIN','COMMIT'):
                    connection.execute(text(statement))
        print('Local private-memory migration applied; no remote SQL executed')
    else:print('Generated database/migrations/20261116_user_memory.sql; no SQL executed')


if __name__=='__main__':main()
