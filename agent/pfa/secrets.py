"""Secret scanner shared by the local recorder and the render server.

Findings never contain the matched value, only its kind and a short redacted hint, so a
scan report is always safe to print, log or upload.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

# (kind, pattern). Patterns are deliberately specific to keep false positives low on
# narrated product copy.
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b")),
    ("github_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{60,}\b")),
    ("openai_key", re.compile(r"\bsk-(?:proj-|live-)?[A-Za-z0-9_-]{32,}\b")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{32,}\b")),
    ("stripe_live_key", re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}\b")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("slack_webhook", re.compile(r"https://hooks\.slack\.com/services/[A-Za-z0-9/]{20,}")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("private_key", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("db_url_with_password", re.compile(r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^\s:/@]+:[^\s@/]{3,}@")),
    ("pfa_token", re.compile(r"\bpfa_[A-Za-z0-9]{32,}\b")),
]

# Env var names whose values are worth looking for on screen.
_SENSITIVE_NAME = re.compile(r"(KEY|SECRET|TOKEN|PASSWORD|PASSWD|PWD|DSN|CREDENTIAL|PRIVATE|AUTH)", re.I)
_MIN_ENV_VALUE_LEN = 8


@dataclass(frozen=True)
class Finding:
    kind: str
    where: str
    hint: str

    def as_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "where": self.where, "hint": self.hint}


def _redact(value: str) -> str:
    if len(value) <= 6:
        return "•" * len(value)
    return f"{value[:3]}…({len(value)} chars)"


def _entropy(s: str) -> float:
    if not s:
        return 0.0
    counts: dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    return -sum((c / len(s)) * math.log2(c / len(s)) for c in counts.values())


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse a dotenv file without evaluating anything."""
    out: dict[str, str] = {}
    try:
        text = path.read_text(errors="ignore")
    except OSError:
        return out
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:]
        name, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        out[name.strip()] = value
    return out


def sensitive_env_values(env: dict[str, str]) -> dict[str, str]:
    """Values worth scanning for: secret-looking names, or long high-entropy values."""
    out: dict[str, str] = {}
    for name, value in env.items():
        if len(value) < _MIN_ENV_VALUE_LEN:
            continue
        if _SENSITIVE_NAME.search(name) or (len(value) >= 20 and _entropy(value) > 3.5):
            out[name] = value
    return out


class SecretScanner:
    """Scans text for known secret formats and for literal values from env files."""

    def __init__(self, env_values: dict[str, str] | None = None):
        self.env_values = env_values or {}

    @classmethod
    def for_repo(cls, repo_dir: Path, extra_env_file: Path | None = None) -> "SecretScanner":
        env: dict[str, str] = {}
        for p in sorted(repo_dir.glob(".env*")):
            if p.is_file() and not p.name.endswith((".example", ".sample", ".template")):
                env.update(parse_env_file(p))
        if extra_env_file:
            env.update(parse_env_file(extra_env_file))
        return cls(sensitive_env_values(env))

    def scan(self, text: str, where: str) -> list[Finding]:
        findings: list[Finding] = []
        if not text:
            return findings
        for kind, pattern in PATTERNS:
            for m in pattern.finditer(text):
                findings.append(Finding(kind, where, _redact(m.group(0))))
        for name, value in self.env_values.items():
            if value in text:
                findings.append(Finding(f"env_value:{name}", where, _redact(value)))
        return findings

    def scan_many(self, items: list[tuple[str, str]]) -> list[Finding]:
        out: list[Finding] = []
        for where, text in items:
            out.extend(self.scan(text, where))
        return out


def redact(text: str, scanner: SecretScanner | None = None) -> str:
    """``text`` with every known secret format (and the scanner's env values) blanked out.

    Used on logs that leave the machine (a runner's agent output), where blocking is not an
    option but a key must never travel.
    """
    if not text:
        return text
    for kind, pattern in PATTERNS:
        text = pattern.sub(f"[redacted {kind}]", text)
    if scanner:
        for name, value in sorted(scanner.env_values.items(), key=lambda kv: -len(kv[1])):
            text = text.replace(value, f"[redacted {name}]")
    return text
