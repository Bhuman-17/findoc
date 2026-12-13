"""Full documentation mirrors; canonical edits live in Production Docs/docs.

No application, database, dataset or credential file is touched. Existing manual
mirror edits cause a conflict instead of being overwritten silently.
"""
from pathlib import Path
from urllib.parse import unquote,urlsplit,quote
import argparse,hashlib,json,os,re

ROOT=Path(__file__).resolve().parents[2]
CANON=ROOT/'Production Docs/docs'
STATE=ROOT/'Production Docs/sync-manifest.json'
SUFFIXES={'.md','.mmd','.html','.xlsx','.png','.svg'}
# Numbered reading order for examiners (generated copies; the canonical source is Production Docs/docs).
ALIASES={
    'Production Docs/01_Initial_System_Blueprint.md':'BLUEPRINT.md',
    'Production Docs/02_High_Level_Architecture.png':'architecture/high_level_architecture.png',
    'Production Docs/02b_Detailed_Architecture.png':'architecture/system_overview.png',
    'Production Docs/02b_Detailed_Architecture.html':'architecture/system_overview.html',
    'Production Docs/03_ADR.md':'ADR.md',
    'Production Docs/04_Detailed_Solution_Design.md':'DETAILED_SOLUTION_DESIGN.md',
    'Production Docs/05_Mentor_QA.md':'Mentor_QA.md',
    'Production Docs/07_Evaluation_and_Langfuse.md':'EVALUATION_AND_LANGFUSE.md',
    'Production Docs/08_Live_Verification_20Nov.md':'LIVE_VERIFICATION_20NOV.md',
    'Production Docs/09_Audit_and_Final_Report_20Nov.md':'AUDIT_AND_FINAL_REPORT_20NOV.md',
    'Production Docs/10_Incident_Render_Startup_20Nov.md':'INCIDENT_RENDER_STARTUP_20NOV.md',
    'Production Docs/11_Known_Limitations_and_v1.1_Roadmap.md':'KNOWN_LIMITATIONS_AND_ROADMAP.md',
    'Production Docs/12_Demo_Script.md':'DEMO.md',
    'Production Docs/13_Security_Review.md':'SECURITY_REVIEW.md',
    'Production Docs/14_Deployment_and_Operations.md':'DEPLOYMENT_AND_OPERATIONS.md',
    'Production Docs/15_Release_Notes_v1.0_and_v1.0.1.md':'RELEASE_NOTES.md',
    'Production Docs/16_Langfuse_Guide.md':'LANGFUSE_GUIDE.md',
    'Production Docs/17_Code_Map.md':'CODE_MAP.md',
    'Production Docs/18_Viva_QA.md':'VIVA_QA.md',
}
INLINE=re.compile(r'(!?\[[^\]\n]*\])\((<[^>\n]+>|[^\s)\n]+)([ \t]+["\'][^\n)]*["\'])?\)')
REFERENCE=re.compile(r'^( {0,3}\[[^\]]+\]:\s*)(<[^>\n]+>|\S+)(.*)$')
HTML_LINK=re.compile(r'((?:href|src)\s*=\s*["\'])([^"\']+)(["\'])',re.I)


TEXT_SUFFIXES={'.md','.mmd','.html','.svg'}


def normalized(path,data):
    """Line endings never count as an edit: Windows checkouts turn LF into CRLF (and back), which
    used to trip the manual-edit check on every sync. Binary files are compared byte for byte."""
    return data.replace(b'\r\n',b'\n') if Path(path).suffix.lower() in TEXT_SUFFIXES else data


def digest(data,path=None):return hashlib.sha256(data if path is None else normalized(path,data)).hexdigest()


def same(path,data):return path.exists() and normalized(path,path.read_bytes())==normalized(path,data)


def local_target(raw,source):
    """Return filesystem target/fragment, or None for a web/fragment-only URL."""
    raw=raw.strip('<>');parsed=urlsplit(raw)
    if not raw or raw.startswith('#'):return None
    if parsed.scheme and parsed.scheme not in ('file',) and not re.match(r'^[A-Za-z]:[/\\]',raw):return None
    value=unquote(parsed.path)
    if parsed.scheme=='file' and re.match(r'^/[A-Za-z]:',value):value=value[1:]
    return ((source.parent/value).resolve(),parsed.fragment,parsed.query)


def relative_url(target,destination,fragment='',query=''):
    relative=os.path.relpath(target,destination.parent).replace('\\','/')
    return quote(relative,safe='/._-~')+('?' + query if query else '')+('#'+fragment if fragment else '')


def rewrite_links(text,source,destination,map_target=lambda p:p):
    def rewrite(raw):
        target=local_target(raw,source)
        if target is None:return raw
        path,fragment,query=target
        return relative_url(map_target(path),destination,fragment,query)
    def inline(match):return match[1]+'('+rewrite(match[2])+(match[3] or '')+')'
    lines=[];fence=None
    for line in text.splitlines(keepends=True):
        start=re.match(r'^\s*(`{3,}|~{3,})',line)
        if start:
            marker=start[1][0]
            if fence is None:fence=marker
            elif fence==marker:fence=None
            lines.append(line);continue
        if fence:lines.append(line);continue
        line=INLINE.sub(inline,line)
        reference=REFERENCE.match(line.rstrip('\r\n'))
        if reference:line=reference[1]+rewrite(reference[2])+reference[3]+('\n' if line.endswith('\n') else '')
        line=HTML_LINK.sub(lambda m:m[1]+rewrite(m[2])+m[3],line)
        lines.append(line)
    return ''.join(lines)


def canonical_files():
    if not CANON.is_dir():raise RuntimeError('Canonical Production Docs/docs is missing')
    return sorted(p for p in CANON.rglob('*') if p.is_file() and p.suffix.lower() in SUFFIXES)


def expected_mirrors():
    expected={}
    def root_target(path):
        return ROOT/'docs'/path.relative_to(CANON) if path.is_relative_to(CANON) else path
    for source in canonical_files():
        destination=ROOT/'docs'/source.relative_to(CANON)
        raw=source.read_bytes()
        if source.suffix.lower() in ('.md','.html'):
            body=rewrite_links(raw.decode('utf-8-sig'),source,destination,root_target)
            notice='<!-- Full generated mirror. Edit Production Docs/docs/'+source.relative_to(CANON).as_posix()+'; run scripts/maintenance/sync_production_docs.py. -->\n\n'
            raw=(notice+body).encode('utf-8')
        expected[destination]=normalized(destination,raw)
    for name,canonical in ALIASES.items():
        source=CANON/canonical;destination=ROOT/name
        if source.suffix.lower() not in ('.md','.html'):      # binary asset (diagram image): byte copy
            expected[destination]=source.read_bytes();continue
        body=rewrite_links(source.read_text(encoding='utf-8-sig'),source,destination)
        notice='<!-- Full generated compatibility copy. Canonical: docs/'+canonical+'. -->\n\n'
        expected[destination]=normalized(destination,(notice+body).encode('utf-8'))
    return expected


def drift():
    return [p.relative_to(ROOT).as_posix() for p,data in expected_mirrors().items() if not same(p,data)]


def assert_synchronized():
    changed=drift()
    if changed:raise RuntimeError('Documentation mirrors differ; merge manual edits into Production Docs/docs, then run sync_production_docs.py: '+', '.join(changed))


def synchronize(initialize=False):
    old=json.loads(STATE.read_text(encoding='utf-8')) if STATE.exists() else {}
    expected=expected_mirrors();conflicts=[]
    for path,data in expected.items():
        if path.exists() and not same(path,data) and not initialize:
            previous=old.get('mirrors',{}).get(path.relative_to(ROOT).as_posix())
            if previous is None or digest(path.read_bytes(),path)!=previous:conflicts.append(path.relative_to(ROOT).as_posix())
    if conflicts:raise RuntimeError('Manual mirror edits preserved; merge into canonical first: '+', '.join(conflicts))
    changed=[]
    for path,data in expected.items():
        if same(path,data):continue
        path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);changed.append(path.relative_to(ROOT).as_posix())
    state={'canonical':'Production Docs/docs','format':2,'line_endings':'ignored (LF-normalised digests)',
        'mirrors':{p.relative_to(ROOT).as_posix():digest(data,p) for p,data in expected.items()}}
    STATE.write_text(json.dumps(state,indent=2)+'\n',encoding='utf-8')
    return changed


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true',help='Read-only drift check')
    parser.add_argument('--initialize',action='store_true',help='Explicit first migration after backing up all existing documents')
    args=parser.parse_args()
    if args.check:assert_synchronized();print('PASS: full documentation mirrors match canonical content and relative paths')
    else:print(json.dumps({'updated':synchronize(args.initialize)},indent=2))
