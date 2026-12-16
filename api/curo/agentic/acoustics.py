"""Delivery measurements from a recorded take (A6), computed on the server with numpy.

Input is a WAV file (PCM 16-bit, mono or stereo, any sample rate); the browser records with
MediaRecorder and converts to WAV before upload. Everything here is a plain measurement of
the signal: loudness, pauses, pitch and its variation, speaking time and, with a transcript,
words per minute. Nothing infers emotion.
"""

from __future__ import annotations

import io
import wave

import numpy as np

FRAME_S = 0.03
MIN_PAUSE_S = 0.35
LONG_PAUSE_S = 1.0
PITCH_MIN_HZ = 75.0
PITCH_MAX_HZ = 400.0
MAX_SECONDS = 180


class AudioError(ValueError):
    pass


def read_wav(data: bytes) -> tuple[np.ndarray, int]:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            if w.getcomptype() != "NONE" or w.getsampwidth() != 2:
                raise AudioError("send 16-bit PCM WAV audio")
            rate = w.getframerate()
            channels = w.getnchannels()
            n = w.getnframes()
            if n / rate > MAX_SECONDS:
                raise AudioError(f"takes are limited to {MAX_SECONDS} seconds")
            raw = w.readframes(n)
    except (wave.Error, EOFError) as exc:
        raise AudioError(f"not a readable WAV file: {exc}") from exc
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if samples.size < rate * 0.5:
        raise AudioError("the take is shorter than half a second")
    return samples, rate


def _frames(x: np.ndarray, size: int) -> np.ndarray:
    n = x.size // size
    return x[: n * size].reshape(n, size)


def _pitch(frame: np.ndarray, rate: int) -> float | None:
    frame = frame - frame.mean()
    if not np.any(frame):
        return None
    corr = np.correlate(frame, frame, mode="full")[frame.size - 1 :]
    lo = int(rate / PITCH_MAX_HZ)
    hi = min(int(rate / PITCH_MIN_HZ), corr.size - 1)
    if hi <= lo:
        return None
    lag = lo + int(np.argmax(corr[lo:hi]))
    if corr[0] <= 0 or corr[lag] / corr[0] < 0.3:  # not periodic enough to be voiced
        return None
    return rate / lag


def analyse(data: bytes, transcript: str | None = None) -> dict:
    x, rate = read_wav(data)
    duration = x.size / rate
    size = max(int(rate * FRAME_S), 1)
    frames = _frames(x, size)
    rms = np.sqrt(np.mean(frames**2, axis=1)) + 1e-9
    db = 20 * np.log10(rms)
    noise_floor = float(np.percentile(db, 10))
    threshold = max(noise_floor + 10.0, -50.0)
    voiced = db > threshold

    # Pauses: silent runs between speech, ignoring the lead-in and the tail.
    pauses: list[float] = []
    if voiced.any():
        first, last = int(np.argmax(voiced)), int(len(voiced) - np.argmax(voiced[::-1]) - 1)
        run = 0
        for v in voiced[first : last + 1]:
            if v:
                if run * FRAME_S >= MIN_PAUSE_S:
                    pauses.append(round(run * FRAME_S, 2))
                run = 0
            else:
                run += 1
        lead_in = first * FRAME_S
        speaking_span = (last - first + 1) * FRAME_S
    else:
        lead_in = duration
        speaking_span = 0.0

    # Pitch on the loudest voiced frames (decimated for speed).
    pitches: list[float] = []
    step = max(1, int(voiced.sum() // 200))
    for i in np.flatnonzero(voiced)[::step]:
        lo, hi = max(0, i - 1) * size, min(len(frames), i + 2) * size
        p = _pitch(x[lo:hi], rate)
        if p:
            pitches.append(p)
    pitch = {}
    if len(pitches) >= 5:
        arr = np.array(pitches)
        semis = 12 * np.log2(arr / np.median(arr))
        pitch = {
            "median_hz": round(float(np.median(arr)), 1),
            "variation_semitones": round(float(np.std(semis)), 2),
            "frames": len(pitches),
        }

    voiced_db = db[voiced] if voiced.any() else db
    out = {
        "duration_s": round(duration, 2),
        "speaking_time_s": round(float(voiced.sum() * FRAME_S), 2),
        "lead_in_s": round(lead_in, 2),
        "volume": {
            "mean_dbfs": round(float(voiced_db.mean()), 1),
            "range_db": round(float(np.percentile(voiced_db, 95) - np.percentile(voiced_db, 5)), 1),
            "noise_floor_dbfs": round(noise_floor, 1),
            "clipping_ratio": round(float(np.mean(np.abs(x) > 0.99)), 4),
        },
        "pauses": {
            "count": len(pauses),
            "long_count": sum(1 for p in pauses if p >= LONG_PAUSE_S),
            "longest_s": max(pauses) if pauses else 0.0,
            "per_minute": round(len(pauses) / (speaking_span / 60), 1) if speaking_span else 0.0,
        },
        "pitch": pitch or {"note": "not enough voiced audio to measure pitch"},
    }
    if transcript:
        from curo.agentic.timing import words

        n = words(transcript)
        out["speech_rate"] = {
            "words": n,
            "wpm": round(n / (speaking_span / 60), 1) if speaking_span else None,
            "basis": "transcript words over the speaking span",
        }
    return out


def alignment(script_segments: list[dict], transcript: str) -> dict:
    """How much of each script segment's wording shows up in the transcript (bag of words)."""
    import re

    def toks(t: str) -> list[str]:
        return re.findall(r"\w+", t.lower())

    said = set(toks(transcript))
    rows = []
    for seg in script_segments:
        ws = [w for w in toks(seg["text"]) if len(w) > 2]
        covered = sum(1 for w in ws if w in said) / len(ws) if ws else 1.0
        rows.append({"id": seg["id"], "coverage": round(covered, 2)})
    overall = round(sum(r["coverage"] for r in rows) / len(rows), 2) if rows else 0.0
    return {
        "segments": rows,
        "overall": overall,
        "missed": [r["id"] for r in rows if r["coverage"] < 0.5],
        "basis": "share of each segment's words (over 2 letters) found in the transcript",
    }
