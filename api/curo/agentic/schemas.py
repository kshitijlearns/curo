"""Payload schemas for each artifact kind.

Agents write these through site actions; the server validates them before saving, so a
malformed or ungrounded output is refused with a message the agent can act on. Fields the
server measures itself (metrics, weighted scores, timings, acoustic readings) are filled in
by the server and are never taken from the model.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Confidence = Literal["low", "medium", "high"]
_REELS = "Reel shortcodes from the creator's profile data"
_SOURCES = "source_id values returned by a search tool"


# ------------------------------------------------------------------ A1 creator profile
class Pillar(_Strict):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(max_length=400)
    evidence_reels: list[str] = Field(
        default_factory=list, max_length=12, description=_REELS
    )  # shortcodes


class AudienceSignal(_Strict):
    signal: str = Field(min_length=1, max_length=300)
    basis: Literal["measured", "inferred"]
    evidence_reels: list[str] = Field(default_factory=list, max_length=12, description=_REELS)


class CreatorProfile(_Strict):
    niche: str = Field(min_length=1, max_length=120)
    sub_niches: list[str] = Field(default_factory=list, max_length=8)
    pillars: list[Pillar] = Field(min_length=1, max_length=6)
    audience_signals: list[AudienceSignal] = Field(default_factory=list, max_length=10)
    voice: str = Field(default="", max_length=400)
    strengths: list[str] = Field(default_factory=list, max_length=6)
    gaps: list[str] = Field(default_factory=list, max_length=6)
    limitations: list[str] = Field(default_factory=list, max_length=8)
    confidence: Confidence


# ------------------------------------------------------------------ A2 trends
class Trend(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,40}$")
    title: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=600)
    platform: str = Field(default="instagram", max_length=40)
    relevance: str = Field(max_length=400)  # why it matters to this creator
    source_ids: list[str] = Field(min_length=1, max_length=8, description=_SOURCES)
    confidence: Confidence


class TrendReport(_Strict):
    trends: list[Trend] = Field(min_length=1, max_length=10)
    limitations: list[str] = Field(default_factory=list, max_length=8)


# ------------------------------------------------------------------ A3 opportunities
CRITERIA = ("niche_fit", "audience", "timing", "differentiation", "feasibility")


class CriterionScore(_Strict):
    score: int = Field(ge=0, le=10)
    rationale: str = Field(min_length=1, max_length=400)
    evidence: list[str] = Field(
        default_factory=list,
        max_length=8,
        description="source_id values, reel shortcodes or trend ids that support the score",
    )


class Opportunity(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,40}$")
    title: str = Field(min_length=1, max_length=120)
    angle: str = Field(min_length=1, max_length=500)
    trend_ids: list[str] = Field(
        default_factory=list, max_length=5, description="ids from the approved trend report"
    )
    scores: dict[
        Literal["niche_fit", "audience", "timing", "differentiation", "feasibility"], CriterionScore
    ]
    risks: list[str] = Field(default_factory=list, max_length=5)


class OpportunitySet(_Strict):
    opportunities: list[Opportunity] = Field(min_length=1, max_length=6)


# ------------------------------------------------------------------ A4 idea and script
class Idea(_Strict):
    opportunity_id: str = Field(description="The opportunity the creator selected")
    title: str = Field(min_length=1, max_length=120)
    premise: str = Field(min_length=1, max_length=800)
    hook_options: list[str] = Field(min_length=1, max_length=4)
    format: str = Field(max_length=80)  # talking head, voiceover b-roll, tutorial …
    why_it_fits: str = Field(max_length=600)
    risks: list[str] = Field(default_factory=list, max_length=5)


class Segment(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,24}$")
    section: Literal["hook", "body", "cta"]
    text: str = Field(min_length=1, max_length=1200)
    delivery_notes: str = Field(default="", max_length=400)


class Claim(_Strict):
    text: str = Field(min_length=1, max_length=400)
    status: Literal["verified", "unverified", "opinion"]
    source_ids: list[str] = Field(default_factory=list, max_length=5, description=_SOURCES)


class Script(_Strict):
    title: str = Field(min_length=1, max_length=120)
    target_duration_s: int = Field(ge=5, le=180)
    segments: list[Segment] = Field(min_length=2, max_length=20)
    claims: list[Claim] = Field(default_factory=list, max_length=12)
    change_note: str = Field(default="", max_length=400)  # what changed from the last version


# ------------------------------------------------------------------ A5 storyboard
class Scene(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,24}$")
    segment_ids: list[str] = Field(
        min_length=1, max_length=6, description="ids of the approved script's segments"
    )
    shot: str = Field(max_length=200)  # wide, medium, close-up, screen recording …
    visual: str = Field(min_length=1, max_length=600)
    on_screen_text: str = Field(default="", max_length=200)
    image_ref: str | None = Field(
        default=None, description="Only an image_ref that website_scene_image returned"
    )
    fallback_text: str = Field(min_length=1, max_length=400)  # shown when there's no image


class Storyboard(_Strict):
    scenes: list[Scene] = Field(min_length=1, max_length=24)


# ------------------------------------------------------------------ A6 take review
class Feedback(_Strict):
    area: Literal["pace", "pauses", "pitch", "volume", "framing", "gaze", "lighting", "script"]
    observation: str = Field(min_length=1, max_length=400)  # what was measured
    suggestion: str = Field(min_length=1, max_length=400)
    segment_id: str | None = None


class TakeReview(_Strict):
    take_id: str = Field(description="The take the creator chose, from the studio state")
    feedback: list[Feedback] = Field(min_length=1, max_length=12)
    summary: str = Field(max_length=600)


# ------------------------------------------------------------------ A7 validation
class Route(_Strict):
    to: Literal["A4", "A5", "A6"]
    reason: str = Field(min_length=1, max_length=400)


class ValidationReport(_Strict):
    summary: str = Field(min_length=1, max_length=800)
    routes: list[Route] = Field(default_factory=list, max_length=6)


PAYLOADS: dict[str, type[BaseModel]] = {
    "creator_profile": CreatorProfile,
    "trend_report": TrendReport,
    "opportunity_set": OpportunitySet,
    "idea": Idea,
    "script": Script,
    "storyboard": Storyboard,
    "take_review": TakeReview,
    "validation_report": ValidationReport,
}
