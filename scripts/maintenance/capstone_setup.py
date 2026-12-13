"""Explicit additive setup; policy embedding calls require --index-vectors."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'backend'))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--enable-rls',action='store_true')
    parser.add_argument('--index-vectors',action='store_true')
    args=parser.parse_args()
    if not args.apply:
        print(json.dumps({'preview':True,'changes':['Add five owner-partitioned educational tables and identity map','Hash-verified seven policy PDFs; no generator execution'],
            'rls':'Explicit --enable-rls after scope/worker regression','embeddings':'Explicit --index-vectors uses existing Azure configuration'}));return
    from app.db.init_db import create_app_tables
    from app.data.capstone import ingest_policies
    from app.db.session import engine
    create_app_tables()
    out={'policies':ingest_policies(index_vectors=args.index_vectors)}
    if args.enable_rls:
        from app.db.row_security import migrate
        out['rls']=migrate(engine)
    print(json.dumps(out))


if __name__=='__main__':main()
