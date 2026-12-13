from __future__ import annotations

import hashlib
import logging
import re
import secrets
import smtplib
import threading
from datetime import datetime, timezone
from email.mime.text import MIMEText
from typing import Any, Optional

from sqlalchemy import select

from app.core.settings import settings
from app.db.models import HumanHandoff
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)


def reference_id() -> str:
    now = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"FD-{now}-{secrets.token_hex(3).upper()}"


_SENT: set[str] = set()          # case ids already emailed by this process (one email per case)
_SENT_LOCK = threading.Lock()
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PRIVATE_KEYS = {"owner_sub", "user_sub", "email", "user_email"}


def user_hash(user_sub: str | None) -> str:
    """Stable, non-reversible id for the reviewer; the email never carries the user's email or sub."""
    return hashlib.sha256(("findoc-review:" + (user_sub or "")).encode()).hexdigest()[:16]


def _plain(item: Any) -> dict:
    if hasattr(item, "model_dump"):
        item = item.model_dump()
    return dict(item) if isinstance(item, dict) else {}


def _flagged(rows: Any) -> tuple[list[dict], bool]:
    from app.finance.policy import ESCALATION_SCORE
    rows = [{k: v for k, v in _plain(r).items() if k not in _PRIVATE_KEYS} for r in (rows or ())]
    flagged = [r for r in rows if r.get("escalation_flag") is True
               or (isinstance(r.get("risk_score"), (int, float)) and not isinstance(r.get("risk_score"), bool)
                   and r["risk_score"] > ESCALATION_SCORE)]
    return (flagged or rows)[:10], bool(flagged)


def _pages(citations: Any) -> list[str]:
    pages = []
    for c in (_plain(c) for c in (citations or ())):
        if str(c.get("source_type") or "").upper() == "SQL" or not c.get("title"):
            continue
        label = f"{c['title']}" + (f", p.{c['page_number']}" if c.get("page_number") else "")
        if label not in pages:
            pages.append(label)
    return pages


def review_email(*, reference: str, query: str, user_sub: str, reason: str, rows: Any = (), citations: Any = (),
                 conversation_id: str | None = None, when: datetime | None = None) -> tuple[str, str]:
    when = when or datetime.now(timezone.utc)
    flagged, any_flagged = _flagged(rows)
    pages = _pages(citations)
    link = f"{settings.frontend_url.rstrip('/')}/#conversation={conversation_id}" if conversation_id else "not available"
    lines = [
        "A FinDoc question needs human review. No trade or approval was executed.",
        "",
        f"Case: {reference}",
        f"Time (UTC): {when.isoformat(timespec='seconds')}",
        f"User (hashed id): {user_hash(user_sub)}",
        f"Reason: {reason}",
        "",
        "Question:",
        _EMAIL.sub("[email removed]", query or ""),
        "",
        ("Flagged rows:" if any_flagged else "Evidence rows (none flagged):") if flagged else "Flagged rows: none",
        *("- " + ", ".join(f"{k}={v}" for k, v in r.items()) for r in flagged),
        "",
        "Policy pages cited:" if pages else "Policy pages cited: none",
        *("- " + p for p in pages),
        "",
        f"Conversation (opens for the signed-in account owner): {link}",
        f"Review queue: GET /api/handoffs (reviewer role), case {reference}",
    ]
    body = _EMAIL.sub("[email removed]", "\n".join(lines))
    return f"FinDoc: human review needed — {reference}", body


class HandoffService:
    """Course S10: quality-triggered human handoff with full context transfer."""

    def should_handoff(
        self,
        *,
        route: str,
        explicit: bool,
        confidence: float,
        no_evidence: bool,
        numeric_verified: bool,
        citation_verified: bool = True,
        conflicting_evidence: bool = False,
        faithfulness: Optional[float] = None,
        relevance: Optional[float] = None,
    ) -> tuple[bool, str | None]:
        if explicit or route == "HANDOFF":
            return True, "Explicit expert-review request"
        # Final-outcome gate: transient warnings and ordinary missing-data answers
        # are NOT human-review incidents. Escalate only unresolved material risks.
        if conflicting_evidence:
            return True, "Conflicting financial evidence requires expert review"
        # Validator warnings are telemetry, not user-facing reviews. A failed
        # number-matching heuristic is not itself evidence of a wrong calculation.
        # Escalate only a confirmed unresolved material conflict (handled above).
        # A no-evidence answer may explain its limitations without review.
        if not citation_verified and confidence < 0.22 and route in {"RAG", "SQL", "HYBRID"} and not no_evidence:
            return True, "Material claims have unresolved attribution and extremely low confidence"
        return False, None

    def _send_email(self, subject: str, body: str) -> None:
        """Send one plain-text email to SUPPORT_EMAIL with the configured SMTP account. Raises on failure."""
        required = {
            "SMTP_HOST": settings.smtp_host,
            "SMTP_USERNAME": settings.smtp_username,
            "SMTP_PASSWORD": settings.smtp_password,
            "APPLICATION_EMAIL": settings.application_email,
            "SUPPORT_EMAIL": settings.support_email,
        }
        missing = [k for k, v in required.items() if not v]
        if missing:
            raise RuntimeError("Missing SMTP settings: " + ", ".join(missing))
        message = MIMEText(body, "plain", "utf-8")
        message["Subject"] = subject
        message["From"] = settings.application_email
        message["To"] = settings.support_email
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
            smtp.starttls()
            smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.sendmail(settings.application_email, [settings.support_email], message.as_string())

    def _deliver_quietly(self, reference: str, subject: str, body: str) -> None:
        try:
            self._send_email(subject, body)
            logger.info("Human review email sent for %s", reference)
        except Exception as exc:  # never affects the answer; warning only, no addresses or credentials
            logger.warning("Human review email for %s not sent (%s)", reference, type(exc).__name__)

    def notify(self, *, reference: str, query: str, user_sub: str, reason: str, rows: Any = (),
               citations: Any = (), conversation_id: str | None = None) -> bool:
        """Queue one review email for a new case (FD-...) in the background. Returns True when queued.

        Off unless HANDOFF_EMAIL_ENABLED=true. One email per case: a repeated call for the same case id is
        ignored and nothing is retried, so a retry can never send the email twice.
        """
        if not settings.handoff_email_enabled or not reference:
            return False
        with _SENT_LOCK:
            if reference in _SENT:
                return False
            _SENT.add(reference)
        try:
            subject, body = review_email(reference=reference, query=query, user_sub=user_sub, reason=reason, rows=rows,
                                         citations=citations, conversation_id=conversation_id)
            threading.Thread(target=self._deliver_quietly, args=(reference, subject, body), daemon=True,
                             name="findoc-review-email").start()
        except Exception as exc:  # the answer is never affected by the email
            logger.warning("Human review email for %s not queued (%s)", reference, type(exc).__name__)
            return False
        return True

    def create(self, *, trace_id: str, user_sub: str, query: str, reason: str, context: dict[str, Any]) -> dict[str, Any]:
        rid = reference_id()
        with SessionLocal() as db:
            db.add(HumanHandoff(
                reference_id=rid,
                trace_id=trace_id,
                user_sub=user_sub,
                query=query,
                reason=reason,
                context_json=context,
            ))
            db.commit()
        queued = self.notify(reference=rid, query=query, user_sub=user_sub, reason=reason,
                             rows=(context or {}).get("sql_rows") or (), citations=(context or {}).get("citations") or (),
                             conversation_id=(context or {}).get("conversation_id"))
        return {"reference_id": rid, "status": "open", "reason": reason, "email_queued": queued}

    def list_open(self, *, user_sub: str | None = None) -> list[dict[str, Any]]:
        # No implicit platform-wide review queue. Missing identity fails closed.
        if not user_sub:
            return []
        with SessionLocal() as db:
            rows = list(db.scalars(
                select(HumanHandoff)
                .where(HumanHandoff.status == "open", HumanHandoff.user_sub == user_sub)
                .order_by(HumanHandoff.created_at.desc())
            ).all())
            return [{
                "reference_id": row.reference_id,
                "trace_id": row.trace_id,
                "query": row.query,
                "reason": row.reason,
                "status": row.status,
                "created_at": row.created_at.isoformat(),
            } for row in rows]


handoff_service = HandoffService()
