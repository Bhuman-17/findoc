"""P3.3 'Add a document' from a PDF link: SSRF guard, size/time limits and PDF magic. Offline (mock transport)."""
import httpx
import pytest

from app.data import open_web
from app.services import url_ingestion as ui


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    # Hostnames resolve "public" unless a test says otherwise; no real DNS in default tests.
    monkeypatch.setattr(open_web, "_host_is_public", lambda host: host not in ("internal.example.com",))


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)


def test_public_pdf_is_saved(tmp_path):
    body = b"%PDF-1.7\n" + b"x" * 5000
    path, final = ui.fetch_pdf("https://www.infosys.com/investors/reports/annual-report-2025.pdf", tmp_path,
                               client=client(lambda r: httpx.Response(200, content=body, headers={"content-type": "application/pdf"})))
    assert path.read_bytes() == body and final.endswith("annual-report-2025.pdf")
    assert path.name.endswith("annual-report-2025.pdf")


@pytest.mark.parametrize("url", ["http://www.infosys.com/report.pdf", "https://localhost/report.pdf", "https://127.0.0.1/report.pdf",
                                 "https://169.254.169.254/latest/meta-data", "https://user:pass@example.com/r.pdf",
                                 "https://internal.example.com/r.pdf", "file:///etc/passwd", "https://example.com/r.pdf?token=abc"])
def test_unsafe_links_are_refused_before_any_request(tmp_path, url):
    def never(request):
        raise AssertionError("no request may be made")
    with pytest.raises(ui.LinkRejected):
        ui.fetch_pdf(url, tmp_path, client=client(never))
    assert not list(tmp_path.iterdir())


def test_redirect_to_a_private_address_is_refused(tmp_path):
    def handler(request):
        return httpx.Response(302, headers={"location": "https://10.0.0.5/secret.pdf"})
    with pytest.raises(ui.LinkRejected, match="redirected"):
        ui.fetch_pdf("https://example.com/report.pdf", tmp_path, client=client(handler))


def test_html_pretending_to_be_a_pdf_is_refused(tmp_path):
    with pytest.raises(ui.LinkRejected, match="not a PDF"):
        ui.fetch_pdf("https://example.com/report.pdf", tmp_path,
                     client=client(lambda r: httpx.Response(200, content=b"<html>login</html>")))
    assert not list(tmp_path.iterdir())


def test_oversized_pdf_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(ui, "MAX_BYTES", 1000)
    with pytest.raises(ui.LinkRejected, match="25 MB"):
        ui.fetch_pdf("https://example.com/report.pdf", tmp_path,
                     client=client(lambda r: httpx.Response(200, content=b"%PDF" + b"x" * 5000)))
    with pytest.raises(ui.LinkRejected, match="25 MB"):
        ui.fetch_pdf("https://example.com/report.pdf", tmp_path,
                     client=client(lambda r: httpx.Response(200, content=b"%PDF", headers={"content-length": "999999"})))
    assert not list(tmp_path.iterdir())


def test_http_errors_are_plain_messages(tmp_path):
    with pytest.raises(ui.LinkRejected, match="HTTP 404"):
        ui.fetch_pdf("https://example.com/missing.pdf", tmp_path, client=client(lambda r: httpx.Response(404)))
