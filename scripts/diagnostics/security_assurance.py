"""Read-only database privilege and RLS assurance; never print connection values."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'backend'))


def main():
    from app.db.session import engine
    from app.db.production_guard import report
    with engine.connect() as c:
        c.exec_driver_sql('SET TRANSACTION READ ONLY')
        result=report(c)
    print(json.dumps(result,indent=2))
    return result


if __name__=='__main__':main()
