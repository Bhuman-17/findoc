"""Live Azure + tools + LangGraph + SQL diagnostic; not browser/Auth0 E2E."""
from pathlib import Path
import json,time,sys
from app.investment.schemas import BoardRequest
from app.investment import service
from app.db.session import SessionLocal
from app.investment.models import BoardRun

ROOT=Path('.findoc/evidence/public-board');ROOT.mkdir(parents=True,exist_ok=True)
OWNER='findoc-isolated-public-e2e-20261017'
cases=[('jio','E2E 20261017 public: 500000 in Jio IPO for 5 years; summarize the available evidence in simple terms.'),('tata','E2E 20261017 public: invest INR 50000 in Tata Steel for five years; summarize the evidence and historical illustration simply.'),('nse','E2E 20261017 public: invest INR 50000 in Asian Paints for 5 years; summarize the public evidence and historical illustration simply.')]
def main():
    for label,objective in cases:
     started=time.monotonic()
     request=BoardRequest(objective=objective,source_mode='indian_market',market_preferences={'symbols':['TATASTEEL'],'horizon_months':36,'history_source':'auto'},risk_preference='balanced')
     created=service.create(OWNER,request)
     target=ROOT/('live-public-'+label+'.json')
     while True:
      data=service.detail(OWNER,created['run_id'])
      data['verification_mode']='Live Azure, public tools, real graph and SQL via internal service; no browser or Auth0 API test.'
      data['diagnostic_seconds']=round(time.monotonic()-started,3)
      target.write_text(json.dumps(data,indent=2,ensure_ascii=False,default=str),encoding='utf-8')
      if data['status'] in service.TERMINAL or data['status']=='paused':break
      if time.monotonic()-started>1250:raise TimeoutError('Diagnostic observation window exceeded; persisted run remains for review')
      time.sleep(2)
     print(json.dumps({'case':label,'run_id':data['run_id'],'status':data['status'],'seconds':data['diagnostic_seconds'],'corrections':data['state'].get('corrections'),'model_calls':data['state'].get('usage',{}).get('llm_calls'),'checkpoints':data['checkpoint_count'],'summary':data['summary']['answer'],'error':data['state'].get('error','')}),flush=True)
    service.workers.shutdown(wait=True)

if __name__=='__main__':main()
