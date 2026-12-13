"""Content-free stage timing, including database calls, copied across threads."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass,field
from threading import Lock
from time import perf_counter
from functools import wraps
import inspect
import json,logging
from sqlalchemy import event
from sqlalchemy.engine import Engine


@dataclass
class Measurements:
    started:float=field(default_factory=perf_counter)
    stages:dict=field(default_factory=dict)
    lock:Lock=field(default_factory=Lock,repr=False)
    first_response_ms:float|None=None
    first_answer_ms:float|None=None
    trace_id:str|None=None
    def add(self,name,seconds):
        with self.lock:
            row=self.stages.setdefault(name,{'calls':0,'milliseconds':0.0})
            row['calls']+=1;row['milliseconds']+=max(0,seconds*1000)
    def snapshot(self):
        with self.lock:return {'elapsed_ms':round((perf_counter()-self.started)*1000,3),
            'stages':{k:{'calls':v['calls'],'milliseconds':round(v['milliseconds'],3)} for k,v in self.stages.items()},
            'first_answer_token_ms':None,'first_answer_token_note':'See model_first_content_token stage when optional streaming diagnostics is enabled; SSE progress is not an answer token. UI receives the verified complete answer.',
            'first_response_ms':self.first_response_ms,'first_answer_result_ms':self.first_answer_ms,
            'official_end_to_end_target_ms':2000,'stage_totals_may_overlap':True,'trace_id':self.trace_id}


CURRENT=ContextVar('findoc_performance',default=None)


@contextmanager
def measure(name):
    start=perf_counter()
    try:yield
    finally:
        tracker=CURRENT.get()
        if tracker is not None:tracker.add(name,perf_counter()-start)


def timed(name):
    """Measure a stage without capturing arguments, SQL or financial contents."""
    def decorate(fn):
        if inspect.iscoroutinefunction(fn):
            @wraps(fn)
            async def async_call(*args,**kwargs):
                with measure(name):return await fn(*args,**kwargs)
            return async_call
        @wraps(fn)
        def call(*args,**kwargs):
            with measure(name):return fn(*args,**kwargs)
        return call
    return decorate


@event.listens_for(Engine,'before_cursor_execute')
def before_query(conn,cursor,statement,parameters,context,executemany):
    context._findoc_started=perf_counter()


@event.listens_for(Engine,'after_cursor_execute')
def after_query(conn,cursor,statement,parameters,context,executemany):
    tracker=CURRENT.get()
    if tracker is not None:tracker.add('database',perf_counter()-context._findoc_started)


class PerformanceMiddleware:
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']!='http':return await self.app(scope,receive,send)
        measurements=Measurements();token=CURRENT.set(measurements)
        async def timed_send(message):
            if message['type']=='http.response.start':
                measurements.first_response_ms=round((perf_counter()-measurements.started)*1000,3)
                headers=list(message.get('headers',[]))
                headers.append((b'server-timing',f'headers;dur={measurements.first_response_ms}'.encode()))
                message={**message,'headers':headers}
            elif message['type']=='http.response.body' and message.get('body') and measurements.first_answer_ms is None:
                if b'"type": "result"' in message['body'] or b'"type":"result"' in message['body'] or b'"answer":' in message['body']:
                    measurements.first_answer_ms=round((perf_counter()-measurements.started)*1000,3)
            await send(message)
        try:await self.app(scope,receive,timed_send)
        finally:
            route=getattr(scope.get('route'),'path','')
            if route in ('/api/query','/api/query/stream','/api/capstone/query'):
                logging.getLogger(__name__).info('request_performance '+json.dumps({'route':route,**measurements.snapshot()}))
            CURRENT.reset(token)
