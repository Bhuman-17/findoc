"""Public headline annotations retain their feature with an explicit paid-call cap."""
from collections import OrderedDict
from copy import deepcopy
import pytest
from app.services import markets_today as markets,cache_service as cache
from app.services.llm_service import llm_service
from app.core.settings import settings


@pytest.fixture
def annotations(monkeypatch):
    monkeypatch.setattr(settings,'app_env','production')
    monkeypatch.setattr(settings,'markets_model_explanations_enabled',True)
    monkeypatch.setattr(settings,'azure_openai_api_key','fixture-only');monkeypatch.setattr(settings,'azure_openai_endpoint','https://fixture.invalid')
    monkeypatch.setattr(markets,'_WHY_LAST',None);monkeypatch.setattr(markets,'_WHY_MEMO',OrderedDict())
    monkeypatch.setattr(cache,'enabled',lambda:False)
    clock=[1000.0];monkeypatch.setattr(markets.time,'monotonic',lambda:clock[0])
    calls=[]
    def complete(*args,**kwargs):calls.append(args);return {'why':['Higher funding costs can pressure margins.']}
    monkeypatch.setattr(llm_service,'json',complete)
    return clock,calls


def rows(headline='Funding costs rise'):
    return [{'url':'https://fixture.invalid/news','headline':headline,'excerpt':'Funding costs rose today.'}]


def test_same_batch_cached_new_batch_capped_and_expiry_allows_one_call(annotations):
    clock,calls=annotations
    first=rows();markets._why(first);assert first[0]['annotation_status']=='generated' and len(calls)==1
    same=rows();markets._why(same);assert same[0]['why_it_matters']==first[0]['why_it_matters'] and len(calls)==1
    changed=rows('New public headline');markets._why(changed);assert len(calls)==1 and changed[0]['annotation_status']=='source_excerpt'
    clock[0]+=900;markets._why(changed);assert len(calls)==2


def test_provider_failure_is_visible_and_not_retried_each_refresh(annotations,monkeypatch):
    from app.services.provider_health import MESSAGE
    clock,calls=annotations
    def fail(*args,**kwargs):calls.append(args);raise TimeoutError('fixture private body')
    monkeypatch.setattr(llm_service,'json',fail)
    first=rows();markets._why(first);assert first[0]['why_it_matters']==MESSAGE
    markets._why(rows());markets._why(rows('different'));assert len(calls)==1


def test_development_never_requests_annotations_by_default(annotations,monkeypatch):
    _,calls=annotations;monkeypatch.setattr(settings,'app_env','development')
    markets._why(rows());assert not calls


def test_distributed_reservation_denial_never_calls_provider(annotations,monkeypatch):
    _,calls=annotations;monkeypatch.setattr(cache,'enabled',lambda:True);monkeypatch.setattr(cache,'get',lambda *a:None)
    monkeypatch.setattr(cache,'reserve_paid_window',lambda *a,**k:False)
    markets._why(rows());assert not calls


def test_shared_cache_reuses_a_batch_after_process_restart(annotations,monkeypatch):
    _,calls=annotations;monkeypatch.setattr(cache,'enabled',lambda:True)
    monkeypatch.setattr(cache,'get',lambda *a:[{'why_it_matters':'Cached public explanation.','annotation_status':'generated'}])
    markets._why(rows());assert not calls


def test_invented_number_is_rejected_even_if_it_is_a_substring(annotations,monkeypatch):
    monkeypatch.setattr(llm_service,'json',lambda *a,**k:{'why':['Revenue rose 5 percent.']})
    items=[{'url':'https://fixture.invalid','headline':'Revenue rose 15 percent','excerpt':'Reported revenue increased.'}]
    markets._why(items);assert '5 percent' not in items[0]['why_it_matters'] and items[0]['annotation_status']=='source_excerpt'


def test_paid_window_reservation_is_atomic_and_not_released(monkeypatch):
    class RedisFixture:
        def __init__(self):self.keys=set();self.options=[]
        def set(self,key,value,**options):
            self.options.append(options)
            if key in self.keys:return False
            self.keys.add(key);return True
    redis=RedisFixture();monkeypatch.setattr(cache,'enabled',lambda:True)
    monkeypatch.setattr(cache,'client',lambda:redis);monkeypatch.setattr(cache,'_CIRCUIT_UNTIL',0)
    assert cache.reserve_paid_window('news-annotation-budget',{'provider':'fixture'},seconds=900)
    assert not cache.reserve_paid_window('news-annotation-budget',{'provider':'fixture'},seconds=900)
    assert len(redis.keys)==1 and redis.options==[{'nx':True,'ex':900},{'nx':True,'ex':900}]


def test_news_batch_has_one_physical_request_even_for_parameter_rejection(annotations,monkeypatch):
    import httpx
    from types import SimpleNamespace
    from openai import BadRequestError
    from app.services.llm_service import LLMService
    monkeypatch.setattr(settings,'llm_provider','openai');monkeypatch.setattr(settings,'openai_api_key','fixture-only')
    calls=[]
    def create(**kwargs):
        calls.append(kwargs)
        raise BadRequestError('fixture rejected reasoning_effort',response=httpx.Response(400,request=httpx.Request('POST','https://fixture.invalid')),body={})
    monkeypatch.setattr(llm_service,'client',SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    monkeypatch.setattr(llm_service,'json',LLMService.json.__get__(llm_service,LLMService))
    items=rows();markets._why(items);markets._why(rows())
    assert len(calls)==1 and items[0]['annotation_status']=='unavailable'
