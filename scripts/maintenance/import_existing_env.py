from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / ".env"
TEMPLATE = ROOT / ".env.example"
FRONTEND_TARGET = ROOT / "frontend" / ".env"
FRONTEND_TEMPLATE = ROOT / "frontend" / ".env.example"

# Values that are safe/important to migrate from an older local FinDoc install.
# DB_NAME is intentionally handled separately: FinDoc v6 requires its own UTF-8
# database and must not fall back to an older Course/RAG database such as rag_db.
BACKEND_KEYS = {
    # providers / secrets
    "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_LLM_DEPLOYMENT",
    "AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "AZURE_OPENAI_API_VERSION",
    "LLAMA_CLOUD_API_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_BASE_URL",
    "AUTH0_DOMAIN", "API_AUDIENCE", "AUTH0_ROLE_NAMESPACE", "HF_TOKEN", "HF_MCP_URL",
    "ALPHA_VANTAGE_API_KEY", "SEC_USER_AGENT", "SMTP_HOST", "SMTP_PORT", "SMTP_USERNAME",
    "SMTP_PASSWORD", "APPLICATION_EMAIL", "SUPPORT_EMAIL", "HANDOFF_EMAIL_ENABLED",
    # database connection (but NOT DB_NAME)
    "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT", "DB_TABLE_NAME", "EMBED_DIM", "PG_DATA_DIR",
    # runtime behaviour
    "APP_ENV", "FRONTEND_URL", "AUTH_MODE", "LOCAL_USER_NAME", "LOCAL_USER_EMAIL", "LOCAL_USER_ROLE",
    "ADMIN_ROLES", "NEWS_TICKER_ENABLED", "NEWS_TICKER_SYMBOLS", "MCP_SERVER_URL", "MCP_ENABLED",
    "HANDOFF_CONFIDENCE_THRESHOLD", "BOOTSTRAP_DEMO_DATA",
    "ELEVENLABS_ENABLED", "ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "ELEVENLABS_AGENT_ID",
    "ELEVENLABS_TTS_MODEL", "ELEVENLABS_TTS_OUTPUT_FORMAT", "ELEVENLABS_STT_MODEL", "ELEVENLABS_AUTO_SPEAK",
    # evaluation / retrieval tuning
    "SLO_ROUTING_ACCURACY", "SLO_RETRIEVAL_HIT5", "SLO_NUMERICAL_CORRECTNESS",
    "SLO_FAITHFULNESS", "SLO_ANSWER_RELEVANCE", "SLO_CITATION_COMPLETENESS",
    "RETRIEVAL_CANDIDATE_K", "RETRIEVAL_ANSWER_TOP_K", "RETRIEVAL_LLM_RERANK",
    "RETRIEVAL_RERANK_POOL", "RETRIEVAL_NEIGHBOR_WINDOW", "RETRIEVAL_MAX_CONTEXT_CHARS",
    "STRUCTURED_BATCH_PAGES", "STRUCTURED_BATCH_CHARS",
}

FRONTEND_KEYS = {
    "VITE_API_BASE_URL", "VITE_AUTH_MODE", "VITE_AUTH0_DOMAIN", "VITE_AUTH0_CLIENT_ID",
    "VITE_AUTH0_AUDIENCE", "VITE_AUTH0_ROLE_NAMESPACE",
}
PLACEHOLDERS = {"your-tenant.auth0.com", "your_client_id", "https://api.example.com/", "https://example.com"}


def parse_env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def write_env(path: Path, values: dict[str, str]) -> None:
    existing_lines = path.read_text(encoding="utf-8", errors="ignore").splitlines() if path.exists() else []
    seen: set[str] = set()
    lines: list[str] = []
    for raw in existing_lines:
        if "=" in raw and not raw.lstrip().startswith("#"):
            k = raw.split("=", 1)[0].strip()
            if k in values:
                lines.append(f"{k}={values[k]}")
                seen.add(k)
                continue
        lines.append(raw)
    for k, v in values.items():
        if k not in seen:
            lines.append(f"{k}={v}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def candidate_roots() -> list[Path]:
    candidates: list[Path] = []
    explicit = os.getenv("FINDOC_PREVIOUS_ENV", "").strip()
    if explicit:
        candidates.append(Path(explicit))
    # Search only the nearby FinDoc workspace, never the whole user profile.
    search_root = ROOT.parent.parent if len(ROOT.parents) >= 2 else ROOT.parent
    try:
        for env in search_root.rglob(".env"):
            try:
                if env.resolve() == TARGET.resolve():
                    continue
            except OSError:
                continue
            if "findoc" not in str(env).lower():
                continue
            lower = str(env).lower()
            if any(part in lower for part in ["node_modules", ".venv", "site-packages"]):
                continue
            candidates.append(env)
    except OSError:
        pass
    unique = {str(x.resolve()): x for x in candidates if x.exists()}
    return sorted(unique.values(), key=lambda x: x.stat().st_mtime, reverse=True)


def meaningful(value: str) -> bool:
    return bool(value and value.strip() and value.strip() not in PLACEHOLDERS and "your_" not in value.lower())


def seed_from_template(current: dict[str, str], template_path: Path) -> None:
    """Populate missing stable defaults before importing secrets from older builds."""
    for key, value in parse_env(template_path).items():
        current.setdefault(key, value)


def main() -> int:
    # Back up an existing environment before normalizing it. Secrets are never printed.
    if TARGET.exists():
        backup_dir = ROOT / ".findoc" / "env-backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / f"env.{datetime.now().strftime('%Y%m%d%H%M%S')}.bak"
        try:
            shutil.copy2(TARGET, backup)
        except OSError:
            pass

    current = parse_env(TARGET)
    front_current = parse_env(FRONTEND_TARGET)

    # Critical v6 fix: a fresh release previously wrote only imported secret keys,
    # so DB_NAME was absent and Settings fell back to legacy rag_db. Seed all stable
    # defaults first (including DB_NAME=findoc_db), then preserve existing values.
    seed_from_template(current, TEMPLATE)
    seed_from_template(front_current, FRONTEND_TEMPLATE)

    imported: list[str] = []
    imported_front: list[str] = []

    for source in candidate_roots():
        vals = parse_env(source)
        for key in BACKEND_KEYS:
            if not meaningful(current.get(key, "")) and meaningful(vals.get(key, "")):
                current[key] = vals[key]
                imported.append(key)
        front_source = source.parent / "frontend" / ".env"
        fvals = parse_env(front_source)
        for key in FRONTEND_KEYS:
            if not meaningful(front_current.get(key, "")) and meaningful(fvals.get(key, "")):
                front_current[key] = fvals[key]
                imported_front.append(key)

    # FinDoc uses a dedicated UTF-8 database. Never attach this application to the
    # legacy Course/RAG database; on this Windows cluster rag_db is WIN1252.
    old_db_name = str(current.get("DB_NAME", "") or "").strip()
    if not old_db_name or old_db_name.lower() == "rag_db":
        if old_db_name.lower() == "rag_db":
            print("[WARN] Legacy DB_NAME=rag_db detected. FinDoc will leave rag_db untouched and use findoc_db instead.")
        current["DB_NAME"] = "findoc_db"

    current.setdefault("AUTH_MODE", "auto")
    current.setdefault("LOCAL_USER_NAME", "Local Financial Analyst")
    current.setdefault("LOCAL_USER_EMAIL", "local@findoc.dev")

    for key in ["VITE_AUTH0_DOMAIN", "VITE_AUTH0_CLIENT_ID", "VITE_AUTH0_AUDIENCE", "VITE_AUTH0_ROLE_NAMESPACE"]:
        if front_current.get(key, "") in PLACEHOLDERS or "your_" in front_current.get(key, "").lower():
            front_current[key] = ""
    front_current.setdefault("VITE_API_BASE_URL", "http://127.0.0.1:8000")

    auth0_ready = (
        meaningful(current.get("AUTH0_DOMAIN", ""))
        and meaningful(current.get("API_AUDIENCE", ""))
        and meaningful(front_current.get("VITE_AUTH0_CLIENT_ID", ""))
    )
    if auth0_ready:
        current["AUTH_MODE"] = "auth0"
        front_current["VITE_AUTH_MODE"] = "auth0"
        if not meaningful(front_current.get("VITE_AUTH0_DOMAIN", "")):
            front_current["VITE_AUTH0_DOMAIN"] = current.get("AUTH0_DOMAIN", "")
        if not meaningful(front_current.get("VITE_AUTH0_AUDIENCE", "")):
            front_current["VITE_AUTH0_AUDIENCE"] = current.get("API_AUDIENCE", "")
    else:
        backend_auth_mode = str(current.get("AUTH_MODE", "auto") or "auto").strip().lower()
        if backend_auth_mode == "auth0":
            backend_auth_mode = "auto"
            current["AUTH_MODE"] = "auto"
        front_current["VITE_AUTH_MODE"] = backend_auth_mode if backend_auth_mode in {"local", "auth0", "auto"} else "auto"

    write_env(TARGET, current)
    write_env(FRONTEND_TARGET, front_current)

    if imported or imported_front:
        print("[OK] Reused existing FinDoc configuration without printing secret values.")
        if imported:
            print("     Backend variables imported: " + ", ".join(sorted(set(imported))))
        if imported_front:
            print("     Frontend variables imported: " + ", ".join(sorted(set(imported_front))))
    else:
        print("[INFO] No additional previous FinDoc credentials were needed; current configuration was preserved.")

    print(f"[OK] Dedicated FinDoc database configured: {current['DB_NAME']} (UTF-8 database will be created/validated by bootstrap).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
