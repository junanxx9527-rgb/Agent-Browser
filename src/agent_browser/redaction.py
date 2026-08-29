from __future__ import annotations

import re


REDACTION_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?[\w.\-+/=]{8,}"), r"\1=[REDACTED]", "credential"),
    (re.compile(r"(?i)bearer\s+[\w.\-+/=]{12,}"), "Bearer [REDACTED]", "bearer_token"),
    (re.compile(r"C:\\Users\\[^\\\s]+"), r"C:\\Users\\[USER]", "windows_user_path"),
    (re.compile(r"/home/[^/\s]+"), "/home/[USER]", "unix_user_path"),
    (re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}"), "[EMAIL]", "email"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "[IP_ADDRESS]", "ip_address"),
]


def redact_text(text: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    redacted = text
    for pattern, replacement, note in REDACTION_PATTERNS:
        redacted, count = pattern.subn(replacement, redacted)
        if count:
            notes.append(note)
    return redacted, sorted(set(notes))
