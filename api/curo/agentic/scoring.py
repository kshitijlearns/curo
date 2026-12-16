"""A3's rubric, applied by the server so the weights can't drift.

The model proposes a 0–10 score and a rationale per criterion and cites evidence; the
server checks the citations, computes the weighted total and sets confidence from how much
of the score rests on real evidence. Missing evidence lowers confidence; it never raises
the score.
"""

from __future__ import annotations

WEIGHTS: dict[str, float] = {
    "niche_fit": 0.25,
    "audience": 0.25,
    "timing": 0.20,
    "differentiation": 0.15,
    "feasibility": 0.15,
}


def score_opportunity(scores: dict[str, dict], known_evidence: set[str] | None = None) -> dict:
    """Weighted total (0–100), evidence coverage and confidence for one opportunity.

    ``scores`` maps each criterion to {"score": 0–10, "evidence": [...]}; ``known_evidence``
    is the set of ids the tools really returned (None skips the check, for the public MCP
    tool where the caller brings its own evidence).
    """
    missing = [c for c in WEIGHTS if c not in scores]
    if missing:
        raise ValueError(f"missing criteria: {', '.join(missing)}")
    total = 0.0
    supported: list[str] = []
    unknown: list[str] = []
    for criterion, weight in WEIGHTS.items():
        entry = scores[criterion]
        raw = entry.get("score")
        if not isinstance(raw, int | float) or not 0 <= raw <= 10:
            raise ValueError(f"{criterion}: score must be a number from 0 to 10")
        total += weight * float(raw) * 10
        evidence = [str(e) for e in entry.get("evidence") or []]
        if known_evidence is not None:
            bad = [e for e in evidence if e not in known_evidence]
            unknown.extend(bad)
            evidence = [e for e in evidence if e in known_evidence]
        if evidence:
            supported.append(criterion)
    coverage = sum(WEIGHTS[c] for c in supported)  # share of the weight backed by evidence
    confidence = "high" if coverage >= 0.8 else "medium" if coverage >= 0.5 else "low"
    return {
        "weighted_total": round(total, 1),
        "evidence_coverage": round(coverage, 2),
        "confidence": confidence,
        "unsupported_criteria": [c for c in WEIGHTS if c not in supported],
        "unknown_evidence": sorted(set(unknown)),
        "weights": WEIGHTS,
    }
