"""
VELTRIX P1.8 — Phase 5 Data Minimization & Privacy Filter
Ensures sensitive tokens, passwords, raw audio buffers, and unrestricted
environment dumps are never exported to Langfuse.
"""

import re
from typing import Any, Dict, List, Set, Union

# Keys that must always be masked/redacted
SENSITIVE_KEY_SUBSTRINGS: Set[str] = {
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "auth_header",
    "private_key",
    "client_secret",
    "access_token",
    "refresh_token",
    "credentials",
    "cookie",
    "audio_bytes",
    "raw_audio",
    "audio_buffer",
    "wav_data",
    "voice_stream",
    "pcm_data",
}

# Regex patterns for accidental tokens in string text
BEARER_TOKEN_PATTERN = re.compile(r"Bearer\s+([A-Za-z0-9\-._~+/]+=*)", re.IGNORECASE)
JWT_PATTERN = re.compile(r"eyJ[A-Za-z0-9\-_]+\.eyJ[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+")
GENERIC_API_KEY_PATTERN = re.compile(r"(?:sk-[a-zA-Z0-9]{20,}|key-[a-zA-Z0-9]{20,})")


def is_sensitive_key(key: str) -> bool:
    """Returns True if the dictionary key contains sensitive terminology."""
    key_lower = str(key).lower().replace("-", "_")
    return any(sub in key_lower for sub in SENSITIVE_KEY_SUBSTRINGS)


def mask_sensitive_strings(text: str) -> str:
    """Masks known token patterns embedded inside arbitrary text."""
    if not isinstance(text, str):
        return text
    
    text = BEARER_TOKEN_PATTERN.sub("Bearer [REDACTED_TOKEN]", text)
    text = JWT_PATTERN.sub("[REDACTED_JWT]", text)
    text = GENERIC_API_KEY_PATTERN.sub("[REDACTED_KEY]", text)
    return text


def sanitize_payload(
    data: Any,
    max_depth: int = 5,
    max_string_len: int = 4096,
) -> Any:
    """
    Recursively scrubs dictionary payloads, tool arguments, and metadata
    before export to external observability backends.
    """
    if max_depth <= 0:
        return "[MAX_DEPTH_EXCEEDED]"

    if data is None or isinstance(data, (int, float, bool)):
        return data

    if isinstance(data, bytes):
        return f"[BINARY_DATA: {len(data)} bytes]"

    if isinstance(data, str):
        masked = mask_sensitive_strings(data)
        if len(masked) > max_string_len:
            return masked[:max_string_len] + f"... [TRUNCATED: total {len(masked)} chars]"
        return masked

    if isinstance(data, dict):
        sanitized_dict = {}
        for k, v in data.items():
            str_key = str(k)
            if is_sensitive_key(str_key):
                sanitized_dict[str_key] = "[REDACTED]"
            else:
                sanitized_dict[str_key] = sanitize_payload(
                    v, max_depth=max_depth - 1, max_string_len=max_string_len
                )
        return sanitized_dict

    if isinstance(data, (list, tuple, set)):
        return [
            sanitize_payload(item, max_depth=max_depth - 1, max_string_len=max_string_len)
            for item in data
        ]

    # Fallback to string representation for other custom objects
    try:
        return mask_sensitive_strings(str(data))[:max_string_len]
    except Exception:
        return "[UNSERIALIZABLE_OBJECT]"
