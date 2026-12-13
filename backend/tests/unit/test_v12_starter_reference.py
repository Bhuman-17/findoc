"""v1.2 (27 Nov): the starter reference loads on Linux (LF) and Windows (CRLF) checkouts; tampering still fails."""
import hashlib
import pytest


def test_starter_reference_hash_accepts_lf_and_crlf_checkouts(tmp_path):
    from app.core.settings import PROJECT_ROOT
    from app.data import capstone
    source = PROJECT_ROOT / 'data/capstone/reference/capstone_finance_risk_and_investment_dataset.md'
    if not source.exists():
        pytest.skip('Official educational assets staged separately')
    lf = source.read_bytes().replace(b'\r\n', b'\n')
    assert hashlib.sha256(lf).hexdigest() == capstone.REFERENCE_HASH
    for name, data in (('lf', lf), ('crlf', lf.replace(b'\n', b'\r\n'))):
        root = tmp_path / name / 'reference'
        root.mkdir(parents=True)
        (root / source.name).write_bytes(data)
        rows = capstone.starter_rows(tmp_path / name)
        assert {k: len(v) for k, v in rows.items()} == {'portfolios': 4, 'portfolio_holdings': 4, 'asset_risk_logs': 3,
                                                        'market_indicators': 3, 'investment_decisions': 3}
    tampered = tmp_path / 'bad' / 'reference'
    tampered.mkdir(parents=True)
    (tampered / source.name).write_bytes(lf + b'\n-- extra\n')
    with pytest.raises(ValueError):
        capstone.starter_rows(tmp_path / 'bad')
