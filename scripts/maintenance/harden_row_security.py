"""Transactional role-gated RLS update; no business-row or ownership changes."""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'backend'))


def apply():
    from sqlalchemy import inspect,text
    from app.db.session import engine
    from app.db.scope import database_scope
    from app.db.row_security import policy_statements
    from app.core.settings import settings
    with database_scope(system=True),engine.begin() as c:
        role=c.execute(text('SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user')).one()
        if role.rolsuper or role.rolbypassrls:raise RuntimeError('Use the existing non-bypass table owner; never a superuser')
        c.execute(text("SET LOCAL lock_timeout='3000ms'"));c.execute(text("SET LOCAL statement_timeout='15000ms'"))
        names=sorted(inspect(c).get_table_names(schema='public'))
        quote=c.dialect.identifier_preparer.quote
        # Refuse rather than wait indefinitely when an active request owns a lock.
        for name in names:c.execute(text('LOCK TABLE public.'+quote(name)+' IN ACCESS EXCLUSIVE MODE'))
        def fingerprints():
            return {name:dict(c.execute(text('SELECT COUNT(*) AS rows, md5(COALESCE(string_agg(md5(t::text),\'\' ORDER BY md5(t::text)),\'\')) AS fingerprint FROM public.'+quote(name)+' AS t')).mappings().one()) for name in names}
        before=fingerprints()
        statements=policy_statements(names,vector_table='data_'+settings.vector_table)
        for statement in statements:c.execute(text(statement))
        after=fingerprints()
        if before!=after:raise RuntimeError('Business-row fingerprint changed; entire policy transaction rolled back')
    return {'status':'PASS','forced_tables':len(statements)//8,'statements':len(statements),
            'unchanged_business_tables':len(names),'rows_and_fingerprints_unchanged':True,
            'before':before,'after':after,'scope':'Maintenance additionally requires inherited table-owner privileges; runtime role separation remains a separate deployment prerequisite'}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');p.add_argument('--output',type=Path)
    args=p.parse_args()
    result=apply() if args.apply else {'preview':True,'changes':['Role-gate existing 25 maintenance policy branches','Keep FORCE RLS and owner boundaries','Verify row fingerprints transactionally; rollback on conflict'],'database_rows_modified':False}
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('before','after')},indent=2))
