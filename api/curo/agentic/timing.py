"""Script timing, estimated from word counts (no model involved).

Short-form delivery runs at roughly 150–170 words a minute; we use 2.6 words a second plus
a short beat between sentences. It's an estimate and is labelled as one.
"""

from __future__ import annotations

import re

WORDS_PER_SECOND = 2.6
SENTENCE_BEAT_S = 0.25
_SENTENCE = re.compile(r"[.!?।]+")
_WORD = re.compile(r"\w+(?:['’]\w+)?", re.UNICODE)


def words(text: str) -> int:
    return len(_WORD.findall(text))


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(text) if s.strip()]


def segment_seconds(text: str) -> float:
    n = words(text)
    beats = max(len(sentences(text)) - 1, 0)
    return round(n / WORDS_PER_SECOND + beats * SENTENCE_BEAT_S, 1)


def script_timing(segments: list[dict], target_duration_s: int | None = None) -> dict:
    rows = []
    elapsed = 0.0
    for seg in segments:
        secs = segment_seconds(seg["text"])
        rows.append(
            {
                "id": seg["id"],
                "section": seg["section"],
                "words": words(seg["text"]),
                "est_seconds": secs,
                "starts_at": round(elapsed, 1),
            }
        )
        elapsed += secs
    total = round(elapsed, 1)
    out = {
        "basis": f"estimate at {WORDS_PER_SECOND} words/second",
        "segments": rows,
        "total_seconds": total,
        "total_words": sum(r["words"] for r in rows),
    }
    if target_duration_s:
        out["target_seconds"] = target_duration_s
        out["off_target_ratio"] = round((total - target_duration_s) / target_duration_s, 2)
    return out
