"""Add a report from a link (P3.3): fetch a PDF server-side under the existing SSRF guard, then ingest it
exactly like an upload.

Guard (app.data.open_web): HTTPS only, public addresses only (resolved and the connected peer), no
credentials or token-like query parameters, redirects re-validated hop by hop. Limits: 25 MB, 45 s,
4 redirects, and the body must start with the PDF signature.
"""
from __future__ import annotations

import re
import time
import uuid
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

MAX_BYTES = 25 * 1024 * 1024       # same as uploads (settings.max_upload_mb)
BUDGET_S = 45.0


class LinkRejected(ValueError):
    pass


def filename_for(url: str) -> str:
    name = unquote(Path(urlsplit(url).path).name or "")
    name = re.sub(r"[^A-Za-z0-9_. -]", "_", name).strip() or "linked-report"
    return (name if name.lower().endswith(".pdf") else name + ".pdf")[:180]


def fetch_pdf(url: str, target_dir: Path, *, client=None) -> tuple[Path, str]:
    """Download one public PDF to target_dir. Returns (path, final_url). Raises LinkRejected with a plain reason."""
    import httpx
    from app.data.open_web import UnsafeURL, _check_peer, safe_public_url
    try:
        current = safe_public_url(url)
    except UnsafeURL as exc:
        raise LinkRejected(f"That link can't be read: {exc}. Use a public https:// link to a PDF.") from None
    owns = client is None
    client = client or httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False,
                                    headers={"User-Agent": "FinDoc-Reports/1.0", "Accept": "application/pdf"})
    deadline = time.monotonic() + BUDGET_S
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{uuid.uuid4().hex[:12]}__{filename_for(url)}"
    try:
        for _hop in range(5):
            with client.stream("GET", current) as response:
                _check_peer(response)
                if response.status_code in (301, 302, 303, 307, 308):
                    try:
                        current = safe_public_url(urljoin(current, response.headers.get("location", "")))
                    except UnsafeURL as exc:
                        raise LinkRejected(f"The link redirected somewhere that can't be read: {exc}.") from None
                    continue
                if response.status_code != 200:
                    raise LinkRejected(f"The site returned HTTP {response.status_code} for that link.")
                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > MAX_BYTES:
                    raise LinkRejected("That PDF is larger than 25 MB. FinDoc reads PDF reports up to 150 pages (max 25 MB).")
                written, head = 0, b""
                with target.open("wb") as out:
                    for chunk in response.iter_bytes():
                        if not head:
                            head = chunk[:8]
                            if not head.startswith(b"%PDF"):
                                raise LinkRejected("That link is not a PDF file. Link directly to the report PDF.")
                        written += len(chunk)
                        if written > MAX_BYTES:
                            raise LinkRejected("That PDF is larger than 25 MB. FinDoc reads PDF reports up to 150 pages (max 25 MB).")
                        if time.monotonic() > deadline:
                            raise LinkRejected("The download took too long. Try again, or download and upload the PDF.")
                        out.write(chunk)
                if not written:
                    raise LinkRejected("That link returned an empty file.")
                return target, current
        raise LinkRejected("That link redirected too many times.")
    except LinkRejected:
        target.unlink(missing_ok=True)
        raise
    except UnsafeURL as exc:
        target.unlink(missing_ok=True)
        raise LinkRejected(f"That link can't be read: {exc}.") from None
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise LinkRejected(f"The PDF could not be downloaded ({type(exc).__name__}).") from None
    finally:
        if owns:
            client.close()
