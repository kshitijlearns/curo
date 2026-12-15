"""The project state machine: stages, what each agent may write when, and the gates.

Only the creator's approval (an API call from the UI, never an agent tool) moves a project
forward. A revision moves it back and marks everything built on the revised artifact stale.
"""

from __future__ import annotations

STAGES: tuple[str, ...] = (
    "PROFILE",
    "DISCOVERY",
    "OPPORTUNITY_SELECTED",
    "IDEA_APPROVED",
    "SCRIPT_APPROVED",
    "STORYBOARD_APPROVED",
    "RECORDING",
    "VALIDATION",
    "READY",
)

KINDS: tuple[str, ...] = (
    "creator_profile",
    "trend_report",
    "opportunity_set",
    "idea",
    "script",
    "storyboard",
    "take_review",
    "validation_report",
)

# The agent that owns each artifact kind.
OWNER: dict[str, str] = {
    "creator_profile": "A1",
    "trend_report": "A2",
    "opportunity_set": "A3",
    "idea": "A4",
    "script": "A4",
    "storyboard": "A5",
    "take_review": "A6",
    "validation_report": "A7",
}

# The stages in which a draft of each kind may be saved.
WRITABLE_IN: dict[str, tuple[str, ...]] = {
    "creator_profile": ("PROFILE",),
    "trend_report": ("DISCOVERY",),
    "opportunity_set": ("DISCOVERY",),
    "idea": ("OPPORTUNITY_SELECTED",),
    "script": ("IDEA_APPROVED",),
    "storyboard": ("SCRIPT_APPROVED",),
    "take_review": ("RECORDING",),
    "validation_report": ("VALIDATION",),
}

# Approving a draft of this kind moves the project to this stage (the gates).
GATE: dict[str, str] = {
    "creator_profile": "DISCOVERY",
    "opportunity_set": "OPPORTUNITY_SELECTED",
    "idea": "IDEA_APPROVED",
    "script": "SCRIPT_APPROVED",
    "storyboard": "STORYBOARD_APPROVED",
    "take_review": "VALIDATION",
    "validation_report": "READY",
}

# What each kind is built from. A draft must cite the current version of each of these,
# and a newer version of any of them makes it stale.
DEPENDS_ON: dict[str, tuple[str, ...]] = {
    "creator_profile": (),
    "trend_report": ("creator_profile",),
    "opportunity_set": ("creator_profile", "trend_report"),
    "idea": ("opportunity_set",),
    "script": ("idea",),
    "storyboard": ("script",),
    "take_review": ("script",),
    "validation_report": ("script", "storyboard", "take_review"),
}

# Dependencies that must be approved (the rest only need to be current, e.g. a trend
# report is evidence for scoring, not a gate of its own).
MUST_BE_APPROVED: dict[str, tuple[str, ...]] = {
    "trend_report": ("creator_profile",),
    "opportunity_set": ("creator_profile",),
    "idea": ("opportunity_set",),
    "script": ("idea",),
    "storyboard": ("script",),
    "take_review": ("script",),
    "validation_report": ("script", "storyboard", "take_review"),
}

# How many times agents may send work back before the creator has to step in.
MAX_AGENT_REVISIONS = 6


def stage_index(stage: str) -> int:
    return STAGES.index(stage)


def dependents(kind: str) -> list[str]:
    """Every kind built (directly or not) on this one, in pipeline order."""
    out: list[str] = []
    frontier = [kind]
    while frontier:
        k = frontier.pop()
        for other, deps in DEPENDS_ON.items():
            if k in deps and other not in out:
                out.append(other)
                frontier.append(other)
    return sorted(out, key=KINDS.index)


def stage_for_revision(kind: str) -> str:
    """The stage a project returns to when an artifact of this kind is revised."""
    return WRITABLE_IN[kind][0]
