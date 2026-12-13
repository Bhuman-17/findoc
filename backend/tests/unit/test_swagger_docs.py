"""Swagger delivery under a strict CSP; no model, auth bypass or database writes."""
import hashlib
from html.parser import HTMLParser
import json
import re
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.docs_ui import ASSETS, install_swagger


class Scripts(HTMLParser):
    def __init__(self):
        super().__init__();self.scripts=[]
    def handle_starttag(self,tag,attrs):
        if tag=='script':self.scripts.append(dict(attrs))


def client(prefix=''):
    app=FastAPI(title='FinDoc fixture',docs_url=None,root_path=prefix)
    install_swagger(app)
    return TestClient(app)


def test_docs_nonce_allows_only_its_bootstrap_and_local_assets():
    c=client();r=c.get('/docs');assert r.status_code==200
    policy=r.headers['content-security-policy'];nonce=re.search(r"'nonce-([^']+)'",policy).group(1)
    parsed=Scripts();parsed.feed(r.text)
    assert len(parsed.scripts)==2
    assert all(s.get('src','').startswith('/docs-assets/') if s.get('src') else s.get('nonce')==nonce for s in parsed.scripts)
    assert "script-src 'self' 'nonce-" in policy and "script-src 'self' 'unsafe-inline'" not in policy
    assert 'cdn.jsdelivr.net' not in r.text and 'fastapi.tiangolo.com' not in r.text
    assert r.headers['cache-control']=='no-store'
    assert '"validatorUrl": null' in r.text and '"persistAuthorization": false' in r.text


def test_nonce_is_different_for_each_response():
    c=client();assert c.get('/docs').headers['content-security-policy']!=c.get('/docs').headers['content-security-policy']


def test_vendored_assets_are_served_locally_with_expected_types_and_hashes():
    c=client();manifest=json.loads((ASSETS/'upstream.json').read_text())
    for f in manifest['files']:
        r=c.get('/docs-assets/'+f['file']);assert r.status_code==200
        assert hashlib.sha256(r.content).hexdigest()==f['sha256']
    assert 'javascript' in c.get('/docs-assets/swagger-ui-bundle.js').headers['content-type']
    assert 'text/css' in c.get('/docs-assets/swagger-ui.css').headers['content-type']
    assert 'image/svg+xml' in c.get('/docs-assets/favicon.svg').headers['content-type']


def test_oauth_redirect_bootstrap_has_matching_nonce():
    r=client().get('/docs/oauth2-redirect');assert r.status_code==200
    nonce=re.search(r"'nonce-([^']+)'",r.headers['content-security-policy']).group(1)
    parsed=Scripts();parsed.feed(r.text)
    assert parsed.scripts and all(s.get('nonce')==nonce for s in parsed.scripts)


def test_proxy_prefix_is_preserved_and_schema_remains_local():
    c=client('/findoc');r=c.get('/docs')
    assert '/findoc/openapi.json' in r.text and '/findoc/docs-assets/swagger-ui-bundle.js' in r.text
    assert '/findoc/docs/oauth2-redirect' in r.text
    schema=c.get('/openapi.json').json()
    assert '/docs' not in schema['paths'] and '/docs/oauth2-redirect' not in schema['paths']


def test_static_assets_do_not_expose_parent_files():
    assert client().get('/docs-assets/%2e%2e/%2e%2e/main.py').status_code==404


def configure_oauth(monkeypatch):
    from app.api import docs_ui
    monkeypatch.setattr(docs_ui.settings,'auth_mode','auth0')
    monkeypatch.setattr(docs_ui.settings,'auth0_domain','login.fixture.invalid')
    monkeypatch.setattr(docs_ui.settings,'auth0_client_id','fixture-public-client')
    monkeypatch.setattr(docs_ui.settings,'api_audience','https://fixture.invalid/api')


def test_oauth_uses_pkce_audience_and_only_the_configured_https_origin(monkeypatch):
    configure_oauth(monkeypatch)
    r=client().get('/docs')
    assert '"usePkceWithAuthorizationCodeGrant": true' in r.text
    assert '"clientId": "fixture-public-client"' in r.text
    assert '"audience": "https://fixture.invalid/api"' in r.text
    assert 'clientSecret' not in r.text
    assert "connect-src 'self' https://login.fixture.invalid;" in r.headers['content-security-policy']
    assert '"persistAuthorization": false' in r.text


def test_oauth_schema_adds_an_alternative_without_bypassing_bearer_validation(monkeypatch):
    configure_oauth(monkeypatch)
    from fastapi import Depends
    from app.services.auth_service import get_current_user
    app=FastAPI(docs_url=None)
    @app.get('/private')
    def private(user=Depends(get_current_user)):return {'authenticated':True}
    install_swagger(app)
    with TestClient(app) as c:
        schema=c.get('/openapi.json').json()
        assert schema['paths']['/private']['get']['security']==[{'HTTPBearer':[]},{'Auth0PKCE':['openid','profile']}]
        flow=schema['components']['securitySchemes']['Auth0PKCE']['flows']['authorizationCode']
        assert flow['authorizationUrl'].startswith('https://login.fixture.invalid/authorize?audience=')
        assert flow['tokenUrl']=='https://login.fixture.invalid/oauth/token'
        assert c.get('/private').status_code==401


def test_invalid_provider_origin_cannot_expand_csp_or_enable_oauth(monkeypatch):
    configure_oauth(monkeypatch)
    from app.api import docs_ui
    for value in ['login.fixture.invalid; https://evil.invalid','https://login.fixture.invalid','bad/path','a..b']:
        monkeypatch.setattr(docs_ui.settings,'auth0_domain',value)
        assert docs_ui.oauth_configuration() is None
        assert 'usePkceWithAuthorizationCodeGrant' not in client().get('/docs').text


def test_existing_local_spa_id_is_used_only_for_the_same_tenant_and_api(monkeypatch,tmp_path):
    configure_oauth(monkeypatch)
    from app.api import docs_ui
    monkeypatch.setattr(docs_ui,'PROJECT_ROOT',tmp_path)
    monkeypatch.setattr(docs_ui.settings,'auth0_client_id','')
    path=tmp_path/'frontend/.env';path.parent.mkdir()
    path.write_text('VITE_AUTH0_DOMAIN=login.fixture.invalid\nVITE_AUTH0_CLIENT_ID=existing-public-client\nVITE_AUTH0_AUDIENCE=https://fixture.invalid/api\nCLIENT_SECRET=must-not-appear\n')
    assert docs_ui.oauth_configuration()['client_id']=='existing-public-client'
    assert 'must-not-appear' not in client().get('/docs').text
    path.write_text(path.read_text().replace('https://fixture.invalid/api','wrong-audience'))
    assert docs_ui.oauth_configuration() is None


def test_capstone_openapi_describes_real_response_and_auth_failures(monkeypatch):
    configure_oauth(monkeypatch)
    from app.main import app
    schema=app.openapi()
    responses=schema['paths']['/api/capstone/query']['post']['responses']
    assert responses['200']['content']['application/json']['schema']['$ref'].endswith('/QueryResponse')
    assert {'401','403','422'}<=set(responses)


def test_oauth_code_and_tokens_are_redacted_without_breaking_access_log_format():
    import logging
    from app.core.logging import QuerySecretFilter
    from uvicorn.logging import AccessFormatter
    record=logging.LogRecord('uvicorn.access',logging.INFO,'fixture',1,'%s - "%s %s HTTP/%s" %d',
        ('127.0.0.1','GET','/docs/oauth2-redirect?code=sensitive-fixture-code&state=public-state','1.1',200),None)
    QuerySecretFilter().filter(record)
    rendered=AccessFormatter('%(request_line)s %(status_code)s').format(record)
    assert 'sensitive-fixture-code' not in rendered and '[REDACTED]' in rendered
    assert 'public-state' in rendered and '200' in rendered
