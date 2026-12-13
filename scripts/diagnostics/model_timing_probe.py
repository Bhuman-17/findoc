"""Explicit one-question live timing diagnostic, using existing Azure configuration."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'backend'))


def main():
    from app.core.settings import settings
    from app.services.llm_service import llm_service
    from app.services.langfuse_service import start_trace,get_client
    settings.performance_streaming_measurement=True  # This process only; never edit .env.
    llm_service.client=llm_service._ensure().with_options(timeout=35)
    trace=start_trace('findoc.performance.public_policy_probe',metadata={'synthetic':True,'private_input':False})
    token=llm_service.begin_usage_tracking(trace_id=trace.trace_id,parent_span_id=getattr(trace.span,'id',None))
    try:
        answer=llm_service.complete('Use only supplied educational facts. Answer in one short sentence; do not approve investments.',
            'An educational asset has risk_score 78 and escalation_flag true. The supplied policy mandates human escalation when score >70 or the flag is true. What action follows?')
        usage=llm_service.usage_snapshot()
        out={'trace_id':trace.trace_id,'answer':answer,'usage':usage,'configuration':'Configured chat model (settings.llm_model); optional streaming measurement enabled only in diagnostic process','invoice_cost':'Not returned by Azure; unknown'}
        trace.update(metadata={'performance':usage['performance'],'usage':{k:usage[k] for k in ('llm_calls','input_tokens','output_tokens','total_tokens')}})
    except Exception as exc:
        out={'status':'LIMITED','error_type':type(exc).__name__,'trace_id':trace.trace_id,'first_token':'Unverified; default non-streaming remains available'}
    finally:
        llm_service.end_usage_tracking(token);trace.end()
        client=get_client()
        if client is not None:client.flush()
    (ROOT/'.findoc/security-capstone-20261101/model-probe.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
    print(json.dumps(out))


if __name__=='__main__':main()
