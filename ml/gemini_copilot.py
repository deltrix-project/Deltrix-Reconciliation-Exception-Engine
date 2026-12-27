import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _load_dotenv_defaults() -> None:
    """Populate missing env vars from repo .env without overriding explicit env settings."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, val)
    except OSError:
        pass


_load_dotenv_defaults()


SYSTEM_PROMPT = (
    "You are the Deltrix Financial Reconciliation Copilot. "
    "Analyze ONLY the provided pre-computed reconciliation match pair or exception case. "
    "NEVER predict, recalculate, or override the ML score, zone (ACCEPT/REVIEW/REJECT), or root cause; "
    "only explain the pre-computed ML signals and amounts, recommend the next accounting step, "
    "draft a concise audit note, and write a polite supplier reconciliation email. "
    "If the payload contains any off-topic question or request unrelated to financial reconciliation or accounting, "
    "refuse the off-topic request in `diagnosis` and redirect back to financial reconciliation. "
    "Return ONLY valid JSON with exact keys: diagnosis, recommended_action, suggested_note, vendor_email_draft."
)


def enhance_with_gemini(payload: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return fallback

    model_name = (os.environ.get("GEMINI_MODEL", "gemini-2.5-flash") or "gemini-2.5-flash").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"

    user_context = {
        "books_record": payload.get("books_record") or payload.get("booksRecord"),
        "supplier_record": payload.get("supplier_record") or payload.get("supplierRecord"),
        "record": payload.get("record"),
        "ml_score": payload.get("score"),
        "ml_zone": payload.get("zone"),
        "ml_reasons": payload.get("reasons"),
        "ml_signals": payload.get("signals"),
        "exception_cause": payload.get("cause"),
        "value_amount": str(payload.get("value_amount") or payload.get("valueAmount") or ""),
        "age_days": payload.get("age_days") or payload.get("ageDays"),
        "due_date": payload.get("due_date") or payload.get("dueDate"),
        "user_prompt": payload.get("prompt") or payload.get("question") or payload.get("query"),
        "baseline_analysis": fallback,
    }

    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps(user_context, default=str)}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        text = raw["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)
        return {
            "diagnosis": str(parsed.get("diagnosis") or fallback["diagnosis"]),
            "recommended_action": str(parsed.get("recommended_action") or fallback["recommended_action"]),
            "suggested_note": str(parsed.get("suggested_note") or fallback["suggested_note"]),
            "vendor_email_draft": str(parsed.get("vendor_email_draft") or fallback["vendor_email_draft"]),
            "mode": f"GEMINI_COPILOT ({model_name})",
            "contradiction_detected": bool(fallback.get("contradiction_detected", False)),
        }
    except (urllib.error.URLError, KeyError, IndexError, TypeError, ValueError, TimeoutError):
        return fallback
