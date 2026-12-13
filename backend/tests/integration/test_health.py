from fastapi.testclient import TestClient
from app.main import app


def test_health_endpoint_always_reports_state():
    client = TestClient(app)
    response = client.get('/api/health')
    assert response.status_code == 200
    body = response.json()
    assert body['service'] == 'FinDoc Analyzer'
    assert body['status'] in {'ok', 'degraded'}


def test_swagger_policy_is_scoped_and_bootstrap_nonce_is_delivered():
    import re
    client=TestClient(app)
    docs=client.get('/docs')
    assert docs.status_code==200 and 'cdn.jsdelivr.net' not in docs.text
    nonce=re.search(r"'nonce-([^']+)'",docs.headers['content-security-policy']).group(1)
    assert f'<script nonce="{nonce}">' in docs.text
    assert docs.headers['x-content-type-options']=='nosniff'
    schema=client.get('/openapi.json')
    assert schema.status_code==200 and '/api/board/runs' in schema.json()['paths']
    policy=schema.headers['content-security-policy']
    assert 'nonce-' not in policy and "default-src 'self'" in policy
    assert 'script-src' not in policy and "'unsafe-eval'" not in policy
    asset=client.get('/docs-assets/swagger-ui-bundle.js')
    assert asset.status_code==200 and asset.headers['x-content-type-options']=='nosniff'
