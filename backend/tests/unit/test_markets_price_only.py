"""Price-only consumers must never start optional news/model work."""
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.services import markets_today as service
from app.api.pages import router
from app.services.auth_service import get_current_user,CurrentUser


def test_price_only_service_does_not_touch_news(monkeypatch):
    called=[]
    def part(name,**kwargs):
        called.append(name)
        assert name!='news','Price-only request must not refresh paid news'
        return {},0
    monkeypatch.setattr(service,'_part',part)
    data=service.today(include_news=False)
    assert called==['prices','movers'] and data['news']==[] and not data['news_loading']


def test_api_defaults_keep_news_enabled_but_client_can_choose_prices_only(monkeypatch):
    calls=[];monkeypatch.setattr(service,'today',lambda **kwargs:calls.append(kwargs) or {'news':[]})
    app=FastAPI();app.include_router(router)
    app.dependency_overrides[get_current_user]=lambda:CurrentUser('fixture','fixture',None,'Analyst')
    with TestClient(app) as client:
        assert client.get('/api/markets/today').status_code==200
        assert client.get('/api/markets/today?include_news=false').status_code==200
    assert calls==[{'include_news':True},{'include_news':False}]
