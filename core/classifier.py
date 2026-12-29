"""Smart clipboard classification, sensitive data masking, and text transformations."""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from urllib.parse import unquote

HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
RGB_COLOR_RE = re.compile(r"^(?:rgb|rgba|hsl|hsla)\(\s*[-0-9.,%\s/]+\)$", re.IGNORECASE)
URL_RE = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)

SENSITIVE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z\-_]{25,}\b")),
    ("OpenAI / Token", re.compile(r"\b(?:sk|pk|ghp|gho|xoxb)-[0-9A-Za-z_\-]{16,}\b")),
    ("Bearer / JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{8,}\b")),
    ("TR IBAN", re.compile(r"\bTR\d{2}\s?(?:\d{4}\s?){5}\d{2}\b", re.IGNORECASE)),
    ("Kart Numarası", re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b")),
    ("Parola Ataması", re.compile(r"(?i)(?:password|parola|sifre|secret|api_key)\s*[:=]\s*['\"]?[^\s'\"]{6,}")),
]

CODE_HINTS: list[tuple[str, list[str]]] = [
    ("python", ["def ", "import ", "from ", "async def ", "class ", "__init__", "pytest", "fastapi", "uvicorn"]),
    ("javascript", ["const ", "let ", "=>", "function ", "document.", "export ", "async function", "console.log"]),
    ("sql", ["select ", "insert into ", "update ", "create table ", "where ", "group by ", "order by "]),
    ("html", ["<!doctype", "<html", "<div", "<script", "</section>", "<svg"]),
    ("css", ["display:", "flex-direction", "border-radius:", "@keyframes", "backdrop-filter:"]),
    ("shell", ["git ", "pip install", "npm ", "docker ", "curl ", "powershell"]),
]


@dataclass
class ClassifiedContent:
    kind: str  # "color" | "url" | "code" | "sensitive" | "text"
    lang: str
    preview: str
    is_sensitive: bool
    sensitive_reason: str
    domain_or_meta: str


def mask_sensitive(text: str) -> str:
    """Create a masked preview string hiding secrets while keeping context."""
    stripped = text.strip()
    if len(stripped) <= 10:
        return "••••••••"
    if "\n" in stripped:
        lines = stripped.splitlines()
        masked_lines = []
        for line in lines[:4]:
            if any(p.search(line) for _, p in SENSITIVE_PATTERNS):
                masked_lines.append(line[:6] + "••••••••" + line[-3:])
            else:
                masked_lines.append(line)
        return "\n".join(masked_lines)
    return f"{stripped[:5]}••••••••{stripped[-4:]}"


def detect_sensitive(text: str) -> str | None:
    """Return sensitive pattern label if text looks like a secret/credential."""
    for label, pattern in SENSITIVE_PATTERNS:
        if pattern.search(text):
            return label
    return None


def detect_code_language(text: str) -> str | None:
    """Heuristically identify programming language from copied code snippet."""
    lower = text.lower()
    stripped = text.strip()
    if len(stripped) < 8:
        return None
    score_best = ("", 0)
    for lang, markers in CODE_HINTS:
        hits = sum(1 for m in markers if m in lower)
        if hits > score_best[1]:
            score_best = (lang, hits)
    if score_best[1] >= 2:
        return score_best[0]
    if score_best[1] == 1 and ("\n" in stripped or ";" in stripped or "{" in stripped or "()" in stripped):
        return score_best[0]
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            json.loads(stripped)
            return "json"
        except Exception:
            pass
    return None


def classify_text(text: str) -> ClassifiedContent:
    """Classify clipboard text into kind, metadata, and masked preview if sensitive."""
    stripped = text.strip()

    if HEX_COLOR_RE.match(stripped) or RGB_COLOR_RE.match(stripped):
        return ClassifiedContent(
            kind="color",
            lang="css-color",
            preview=stripped,
            is_sensitive=False,
            sensitive_reason="",
            domain_or_meta=stripped.upper() if stripped.startswith("#") else stripped,
        )

    sensitive_reason = detect_sensitive(stripped)
    if sensitive_reason:
        return ClassifiedContent(
            kind="sensitive",
            lang="secret",
            preview=mask_sensitive(stripped),
            is_sensitive=True,
            sensitive_reason=sensitive_reason,
            domain_or_meta=sensitive_reason,
        )

    if URL_RE.match(stripped) and "\n" not in stripped:
        host = stripped.split("://", 1)[1].split("/", 1)[0]
        return ClassifiedContent(
            kind="url",
            lang="url",
            preview=stripped,
            is_sensitive=False,
            sensitive_reason="",
            domain_or_meta=host,
        )

    code_lang = detect_code_language(stripped)
    if code_lang:
        return ClassifiedContent(
            kind="code",
            lang=code_lang,
            preview="\n".join(stripped.splitlines()[:6]),
            is_sensitive=False,
            sensitive_reason="",
            domain_or_meta=code_lang.upper(),
        )

    line_count = len(stripped.splitlines())
    return ClassifiedContent(
        kind="text",
        lang="plain",
        preview=stripped[:240],
        is_sensitive=False,
        sensitive_reason="",
        domain_or_meta=f"{len(stripped)} krk" + (f" • {line_count} satır" if line_count > 1 else ""),
    )


def apply_transform(text: str, action: str) -> tuple[bool, str]:
    """Transform clipboard text cleanly without crashing on malformed inputs."""
    if action == "upper":
        return True, text.upper()
    if action == "lower":
        return True, text.lower()
    if action == "title":
        return True, text.title()
    if action == "trim_single":
        return True, re.sub(r"\s+", " ", text).strip()
    if action == "json_pretty":
        try:
            obj = json.loads(text.strip())
            return True, json.dumps(obj, ensure_ascii=False, indent=2)
        except Exception as exc:
            return False, f"Geçerli JSON değil: {exc}"
    if action == "json_minify":
        try:
            obj = json.loads(text.strip())
            return True, json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        except Exception as exc:
            return False, f"Geçerli JSON değil: {exc}"
    if action == "url_decode":
        return True, unquote(text)
    if action == "b64_decode":
        try:
            raw = base64.b64decode(text.strip(), validate=True)
            return True, raw.decode("utf-8", errors="replace")
        except Exception as exc:
            return False, f"Geçersiz Base64: {exc}"
    if action == "ascii_tr":
        tr_map = str.maketrans("çğıİöşüÇĞÖŞÜ", "cgiIosuCGOSU")
        return True, text.translate(tr_map)
    return False, "Bilinmeyen dönüştürme işlemi."
