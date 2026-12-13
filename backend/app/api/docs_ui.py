"""Self-hosted Swagger UI with response-scoped script nonces."""
from pathlib import Path
import re
import secrets
from urllib.parse import urlencode
from dotenv import dotenv_values
from fastapi import FastAPI, Request
from fastapi.openapi.docs import get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from app.core.settings import settings, PROJECT_ROOT

ASSETS = Path(__file__).resolve().parents[1] / 'static' / 'swagger'


def oauth_configuration():
    """Only public configuration; never emit settings or read a client secret.

    Existing local SPA configuration is reused only for the same tenant/audience.
    Deployed backends may set AUTH0_CLIENT_ID to that existing public SPA ID.
    """
    domain=settings.auth0_domain.strip().lower()
    if (settings.auth_mode.lower()=='local' or not settings.api_audience or
            not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?',domain) or '..' in domain):
        return None
    client_id=settings.auth0_client_id
    if not client_id:
        source=PROJECT_ROOT/'frontend/.env'
        public=dotenv_values(source) if source.is_file() else {}
        if (str(public.get('VITE_AUTH0_DOMAIN','')).strip().lower()==domain and
                public.get('VITE_AUTH0_AUDIENCE')==settings.api_audience):
            client_id=public.get('VITE_AUTH0_CLIENT_ID','')
    if not client_id or not re.fullmatch(r'[A-Za-z0-9_-]{1,256}',client_id):return None
    return {'origin':f'https://{domain}', 'client_id':client_id,
            'audience':settings.api_audience}


def _with_nonce(response: HTMLResponse, *, oauth_origin=None) -> HTMLResponse:
    nonce = secrets.token_urlsafe(24)
    html = response.body.decode('utf-8').replace('<script>', f'<script nonce="{nonce}">')
    # Scope this policy to documentation. Other responses retain the existing CSP.
    policy = ("default-src 'self'; script-src 'self' 'nonce-" + nonce + "'; "
              "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
              "connect-src 'self'" + (" " + oauth_origin if oauth_origin else "") + "; font-src 'self' data:; object-src 'none'; "
              "base-uri 'self'; frame-ancestors 'none'")
    return HTMLResponse(html, headers={'Content-Security-Policy': policy, 'Cache-Control': 'no-store'})


def install_swagger(app: FastAPI) -> None:
    app.mount('/docs-assets', StaticFiles(directory=ASSETS), name='swagger-assets')
    original_openapi=app.openapi

    def openapi_with_auth0():
        schema=original_openapi()
        oauth=oauth_configuration()
        if oauth:
            schemes=schema.setdefault('components',{}).setdefault('securitySchemes',{})
            schemes['Auth0PKCE']={'type':'oauth2',
                'description':'Sign in with the existing FinDoc Auth0 SPA. PKCE is enabled; leave client secret empty. Tokens stay in this page memory. The exact Swagger callback and origin must be allowed in Auth0.',
                'flows':{'authorizationCode':{
                    'authorizationUrl':oauth['origin']+'/authorize?'+urlencode({'audience':oauth['audience']}),
                    'tokenUrl':oauth['origin']+'/oauth/token',
                    'scopes':{'openid':'Sign in','profile':'Basic profile'}}}}
            for path in schema.get('paths',{}).values():
                for operation in path.values():
                    if isinstance(operation,dict):
                        rules=operation.get('security',[])
                        if any('HTTPBearer' in rule for rule in rules) and not any('Auth0PKCE' in rule for rule in rules):
                            rules.append({'Auth0PKCE':['openid','profile']})
        return schema
    app.openapi=openapi_with_auth0

    @app.get('/docs', include_in_schema=False)
    async def swagger(request: Request):
        prefix = request.scope.get('root_path', '').rstrip('/')
        redirect = app.swagger_ui_oauth2_redirect_url
        oauth=oauth_configuration()
        init_oauth=({'clientId':oauth['client_id'],'appName':'FinDoc Swagger',
                     'usePkceWithAuthorizationCodeGrant':True,'scopes':'openid profile',
                     'additionalQueryStringParams':{'audience':oauth['audience']}} if oauth else None)
        # Use the browser's actual origin rather than trusting forwarded Host headers.
        callback=prefix+redirect if redirect else None
        return _with_nonce(get_swagger_ui_html(
            openapi_url=prefix + app.openapi_url,
            title=app.title + ' - Swagger UI',
            swagger_js_url=prefix + '/docs-assets/swagger-ui-bundle.js',
            swagger_css_url=prefix + '/docs-assets/swagger-ui.css',
            swagger_favicon_url=prefix + '/docs-assets/favicon.svg',
            oauth2_redirect_url=callback,
            init_oauth=init_oauth,
            swagger_ui_parameters={'displayRequestDuration': True, 'validatorUrl': None,
                                   'persistAuthorization': False},
        ),oauth_origin=oauth['origin'] if oauth else None)

    if app.swagger_ui_oauth2_redirect_url:
        @app.get(app.swagger_ui_oauth2_redirect_url, include_in_schema=False)
        async def oauth_redirect():
            return _with_nonce(get_swagger_ui_oauth2_redirect_html())
