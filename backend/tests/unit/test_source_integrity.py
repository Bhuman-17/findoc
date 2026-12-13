from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def test_supplied_pdf_is_preserved_unchanged():
    path = ROOT / "data" / "reports" / "TechVision_Annual_Report_2024.pdf"
    assert _digest(path) == "2185ff5827609eec1ac5f957f5e1e78f64647d796231ea9aad0f4ecf3d6fadc8"


def test_supplied_sql_is_preserved_unchanged():
    path = ROOT / "database" / "techvision_financial_data.sql"
    assert _digest(path) == "a89a4a99fbd441ad9196bf5aa4b19025750b4b82373270bca0473b273bc43f52"
