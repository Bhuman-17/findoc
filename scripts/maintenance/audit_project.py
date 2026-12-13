"""Read-only source inventory and dependency audit; excludes private runtime trees."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]
PROTECTED={'.git','.findoc','.playwright-mcp','.venv','node_modules','__pycache__',
    '.pytest_cache','logs','storage','uploads','dist'}
HISTORICAL={'COMPLETION_EVIDENCE.md','CURRENT_REQUIREMENTS_AUDIT.md','PLATFORM_PROGRESS.md',
    'RELIABILITY_AUDIT.md','SKILLS_UPGRADE.md'}
CANONICAL={'ARCHITECTURE.md','LANGGRAPH_GUIDE.md','QA_STATUS.md','README.md','AGENTS.md',
    'INTEGRATION_SETUP.md','DEMO.md','PLATFORM_STATUS.md'}
TEXT={'.py','.md','.mjs','.js','.jsx','.json','.ps1','.bat','.yml','.yaml','.html','.toml'}


def inventory():
    rows=[]
    def walk(directory):
        for path in sorted(directory.iterdir()):
            relative=path.relative_to(ROOT).as_posix()
            if path.is_symlink():
                rows.append({'path':relative,'classification':'Required','reason':'Symlink retained; not followed'});continue
            if path.is_dir():
                if path.name in PROTECTED:
                    rows.append({'path':relative+'/','classification':'Required','reason':'Protected private/runtime/dependency tree; descendants retained, not enumerated'})
                else:walk(path)
                continue
            if path.name.startswith('.env') and path.name!='.env.example':
                category,reason='Required','Protected credential configuration; contents never inventoried'
            elif path.name in HISTORICAL:category,reason='Archive','Dated verification/planning; preserve original and compatibility reference'
            elif path.name.startswith('FinDoc_Enterprise_') or path.suffix=='.xlsx':category,reason='Consolidate','Project design/tracker; establish authority from contents and user approval'
            elif path.parent==ROOT and path.suffix in ('.pdf','.zip'):category,reason='Archive','Historical deliverable/export; preserve and check references before movement'
            else:category,reason='Required','Application, build, fixture, evaluation or current developer documentation'
            row={'path':relative,'classification':category,'reason':reason}
            try:
                row['bytes']=path.stat().st_size
                if category in ('Archive','Consolidate') or path.name in CANONICAL:row['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:row['read_status']='LIMITED_UNREADABLE_PRESERVED'
            rows.append(row)
    walk(ROOT)
    candidates=[r for r in rows if r['classification'] in ('Archive','Consolidate')]
    for row in candidates:row['references']=[]
    for source in rows:
        path=ROOT/source['path']
        if path.suffix not in TEXT or not path.is_file():continue
        try:body=path.read_text(encoding='utf-8-sig')
        except (OSError,UnicodeError):continue
        for row in candidates:
            if row['path']!=source['path'] and (row['path'] in body or Path(row['path']).name in body):row['references'].append(source['path'])
    return {'root':str(ROOT),'counts':dict(Counter(r['classification'] for r in rows)),
        'permanent_deletion_candidates':[], 'files':rows,
        'git_status':subprocess.run(['git','status','--short','--untracked-files=no'],cwd=ROOT,capture_output=True,text=True).stdout.splitlines()}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=ROOT/'.findoc/master-20261101/project-audit.json');args=parser.parse_args()
    out=args.output.resolve()
    if not out.is_relative_to(ROOT/'.findoc'):raise ValueError('Keep diagnostic inventory outside active docs/source exports')
    out.parent.mkdir(parents=True,exist_ok=True);result=inventory();out.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'counts':result['counts'],'permanent_deletions':0,'limited_reads':sum(bool(r.get('read_status')) for r in result['files'])}))


if __name__=='__main__':main()
