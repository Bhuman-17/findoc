"""Admin-only, cached transport diagnosis. GET /models never generates tokens."""
import os
import time
from threading import Lock
from app.core.settings import settings
from app.core.model_provider import sdk_client

_LOCK=Lock()
_LAST=None
_RESULT=None


def cause_classes(error):
    result=[];seen=set()
    while error is not None and id(error) not in seen and len(result)<6:
        seen.add(id(error));result.append(type(error).__name__)
        error=error.__cause__ or error.__context__
    return result


def check():
    global _LAST,_RESULT
    base={'provider':settings.llm_provider,'model':settings.llm_model,'configured':settings.model_configured,'generation_calls':0}
    if os.getenv('FINDOC_CLOUD_IO_DISABLED','').lower() in ('1','true'):
        return {**base,'state':'offline_disabled'}
    if not settings.model_configured:return {**base,'state':'not_configured'}
    with _LOCK:
        now=time.monotonic()
        if _LAST is not None and now-_LAST<300:return {**_RESULT,'cached':True}
        started=now;client=None
        result={**base,'cached':False}
        try:
            client=sdk_client(timeout=5)
            invalid=[]
            for name,value in client.default_headers.items():
                if value is None or not isinstance(value,str):continue
                try:value.encode('ascii')
                except UnicodeEncodeError:invalid.append(name);continue
                if value!=value.strip() or any(ord(c)<32 or ord(c)==127 for c in value):invalid.append(name)
            result['header_format_valid']=not invalid
            result['invalid_header_names']=invalid
            if invalid:result['state']='invalid_header'
            else:
                # SDK max_retries=0: one free read only; never completions/embeddings.
                response=client.models.with_raw_response.list(timeout=5)
                result.update(state='reachable',http_status=response.status_code)
                response.http_response.close()
        except Exception as error:
            result.update(state='unreachable',error_class=type(error).__name__,cause_classes=cause_classes(error),http_status=getattr(error,'status_code',None))
        finally:
            if client is not None:
                try:client.close()
                except Exception:pass
        result['latency_ms']=round((time.monotonic()-started)*1000,1)
        _LAST=time.monotonic();_RESULT=result
        return dict(result)
