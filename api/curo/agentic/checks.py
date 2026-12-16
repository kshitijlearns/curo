"""A7's deterministic checks. The validation agent explains them and routes fixes; the
pass/warn/fail results and the readiness label come from here, not from the model.

Readiness is a heuristic about whether the reel is ready to post. It is not a prediction
of views or engagement.
"""

from __future__ import annotations

from datetime import timedelta

import psycopg

from curo import clock
from curo.agentic import timing
from curo.agentic.acoustics import alignment

GREETINGS = ("hi guys", "hey guys", "hello", "welcome back", "namaste dosto", "hi everyone")
HOOK_MAX_S = 4.0
PACE_WPM = (120, 190)
TREND_FRESH_DAYS = 30
SOURCES_OLD_DAYS = 14


def _approved(conn, pid, kind):
    return conn.execute(
        """select * from public.agentic_artifacts where project_id = %s and kind = %s
              and status = 'approved' order by version desc limit 1""",
        (pid, kind),
    ).fetchone()


def _check(cid, result, detail, route=None):
    return {"id": cid, "result": result, "detail": detail, **({"route_to": route} if route else {})}


def run(conn: psycopg.Connection, pid) -> dict:
    out: list[dict] = []
    script = _approved(conn, pid, "script")
    storyboard = _approved(conn, pid, "storyboard")
    review = _approved(conn, pid, "take_review")
    trends = conn.execute(
        """select * from public.agentic_artifacts where project_id = %s and kind = 'trend_report'
              and status in ('draft', 'approved') order by version desc limit 1""",
        (pid,),
    ).fetchone()

    if script:
        s = script["payload"]
        hook = next((g for g in s["segments"] if g["section"] == "hook"), None)
        hook_s = timing.segment_seconds(hook["text"]) if hook else 0
        opener = hook["text"].lower().strip() if hook else ""
        if not hook:
            out.append(_check("hook", "fail", "No hook segment", "A4"))
        elif opener.startswith(GREETINGS):
            out.append(_check("hook", "warn", "The hook opens with a greeting", "A4"))
        elif hook_s > HOOK_MAX_S:
            out.append(
                _check(
                    "hook",
                    "warn",
                    f"The hook runs about {hook_s}s (aim for {HOOK_MAX_S}s or less)",
                    "A4",
                )
            )
        else:
            out.append(_check("hook", "pass", f"Hook about {hook_s}s"))
        t = s.get("timing") or timing.script_timing(s["segments"], s["target_duration_s"])
        off = abs(t.get("off_target_ratio", 0))
        out.append(
            _check(
                "length",
                "pass" if off <= 0.2 else "warn",
                f"Estimated {t['total_seconds']}s against a {s['target_duration_s']}s target",
                None if off <= 0.2 else "A4",
            )
        )
        long_sentences = [
            x for g in s["segments"] for x in timing.sentences(g["text"]) if timing.words(x) > 22
        ]
        out.append(
            _check(
                "clarity",
                "pass" if not long_sentences else "warn",
                "Sentences are short"
                if not long_sentences
                else f"{len(long_sentences)} sentences run over 22 words",
                None if not long_sentences else "A4",
            )
        )
        unverified = [c["text"] for c in s["claims"] if c["status"] == "unverified"]
        out.append(
            _check(
                "claims",
                "fail" if unverified else "pass",
                f"{len(unverified)} unverified factual claims"
                if unverified
                else "Every factual claim has a source",
                "A4" if unverified else None,
            )
        )
        has_cta = any(g["section"] == "cta" for g in s["segments"])
        out.append(
            _check(
                "cta",
                "pass" if has_cta else "fail",
                "Has a call to action" if has_cta else "No call to action",
                None if has_cta else "A4",
            )
        )
    else:
        out.append(_check("script", "fail", "No approved script", "A4"))

    if storyboard and script:
        seg_ids = {g["id"] for g in script["payload"]["segments"]}
        covered = {x for sc in storyboard["payload"]["scenes"] for x in sc["segment_ids"]}
        ok = seg_ids <= covered and storyboard["input_version_refs"][0]["artifact_id"] == str(
            script["id"]
        )
        out.append(
            _check(
                "storyboard",
                "pass" if ok else "fail",
                "Every segment has a scene for this script"
                if ok
                else "The storyboard doesn't match the approved script",
                None if ok else "A5",
            )
        )
    else:
        out.append(_check("storyboard", "fail", "No approved storyboard", "A5"))

    if review:
        take = conn.execute(
            "select * from public.agentic_takes where project_id = %s and id::text = %s",
            (pid, review["payload"]["take_id"]),
        ).fetchone()
        m = (take or {}).get("measurements") or {}
        a = m.get("audio") or {}
        wpm = (a.get("speech_rate") or {}).get("wpm")
        if wpm:
            ok = PACE_WPM[0] <= wpm <= PACE_WPM[1]
            out.append(
                _check(
                    "pace",
                    "pass" if ok else "warn",
                    f"{wpm} words a minute (comfortable range {PACE_WPM[0]}–{PACE_WPM[1]})",
                    None if ok else "A6",
                )
            )
        vol = a.get("volume") or {}
        if vol.get("clipping_ratio", 0) > 0.01:
            out.append(
                _check("audio", "warn", "The audio clips in places; record a little quieter", "A6")
            )
        elif vol.get("mean_dbfs") is not None and vol["mean_dbfs"] < -35:
            out.append(_check("audio", "warn", "Speech is quiet; move closer to the mic", "A6"))
        elif vol:
            out.append(_check("audio", "pass", "Speech level is fine"))
        if take and take["transcript"] and script:
            al = alignment(script["payload"]["segments"], take["transcript"])
            ok = al["overall"] >= 0.75 and not al["missed"]
            out.append(
                _check(
                    "script_match",
                    "pass" if ok else "warn",
                    f"{int(al['overall'] * 100)}% of the script's words were said"
                    + (f"; segments missed: {', '.join(al['missed'])}" if al["missed"] else ""),
                    None if ok else "A6",
                )
            )
        v = m.get("visual") or {}
        if v.get("face_present_ratio") is not None:
            ok = v["face_present_ratio"] >= 0.8
            out.append(
                _check(
                    "framing",
                    "pass" if ok else "warn",
                    f"Face in frame {int(v['face_present_ratio'] * 100)}% of the take",
                    None if ok else "A6",
                )
            )
    else:
        out.append(_check("take", "fail", "No take was chosen", "A6"))

    if trends:
        now = clock.now()
        latest_pub = [
            t.get("observed", {}).get("latest_published_at") for t in trends["payload"]["trends"]
        ]
        retrieved = trends["created_at"]
        if retrieved < now - timedelta(days=SOURCES_OLD_DAYS):
            out.append(
                _check(
                    "trend_freshness",
                    "warn",
                    f"Trend research is over {SOURCES_OLD_DAYS} days old; re-check it",
                    None,
                )
            )
        elif not any(latest_pub):
            out.append(
                _check("trend_freshness", "warn", "Trend sources give no publish dates", None)
            )
        else:
            newest = max(p for p in latest_pub if p)
            from datetime import datetime

            age = (now - datetime.fromisoformat(newest)).days
            out.append(
                _check(
                    "trend_freshness",
                    "pass" if age <= TREND_FRESH_DAYS else "warn",
                    f"Newest trend source is {age} days old",
                )
            )

    fails = sum(1 for c in out if c["result"] == "fail")
    warns = sum(1 for c in out if c["result"] == "warn")
    readiness = "needs_work" if fails else ("ready" if warns <= 1 else "nearly_ready")
    return {
        "checks": out,
        "readiness": readiness,
        "basis": "Rule-based checks on the script, storyboard and chosen take. "
        "It says whether the reel is ready to post, not how it will perform.",
    }
