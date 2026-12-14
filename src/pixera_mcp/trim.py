"""Keep Pixera results small enough for a model's context.

Pixera returns many structures as JSON inside a string (``get...Json`` methods),
and some carry base64 thumbnails of 80k characters each. Both are handled here.
"""

from __future__ import annotations

import json
import re
from typing import Any

_BASE64 = re.compile(r"^[A-Za-z0-9+/=\r\n]+$")
LONG_STRING = 1500


def compact(value: Any) -> Any:
    """Parse JSON strings and replace binary blobs with a short note, recursively."""
    if isinstance(value, str):
        stripped = value.strip()
        if len(stripped) > 1 and stripped[0] in "{[":
            try:
                return compact(json.loads(stripped))
            except ValueError:
                pass
        if len(value) > LONG_STRING and (value.startswith("data:") or _BASE64.match(value[:4000])):
            return f"<base64 data, {len(value)} chars omitted>"
        return value
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [compact(v) for v in value]
    return value


def render(value: Any, max_chars: int = 20000) -> str:
    """JSON text of a compacted result, cut at ``max_chars`` with a note."""
    text = json.dumps(compact(value), ensure_ascii=False)
    if len(text) <= max_chars:
        return text
    return (
        text[:max_chars]
        + f"\n... truncated: {len(text)} chars in total. Narrow the request or raise max_chars."
    )
