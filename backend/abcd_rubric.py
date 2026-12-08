"""Official Google & YouTube ABCDs Detector Framework Rubric.

Aligned with google-marketing-solutions/abcds-detector (13 Core Universal Features)
plus YouTube Shorts (9:16) extensions.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ABCDFeatureSpec:
    feature_id: str
    name: str
    pillar: str  # ATTENTION | BRANDING | CONNECTION | DIRECTION
    weight: float
    first_5s_critical: bool
    description: str
    evaluation_question: str
    formats: tuple[str, ...] = ("16:9", "9:16")


CORE_ABCD_FEATURES: list[ABCDFeatureSpec] = [
    # --- ATTENTION (5 features) ---
    ABCDFeatureSpec(
        feature_id="a_heartbeat_story_arc",
        name="Heartbeat Story Arc & Quick Pacing",
        pillar="ATTENTION",
        weight=1.2,
        first_5s_critical=True,
        description="Dynamic opening hook, escalating narrative beats, and brisk pacing (especially within the first 5 seconds).",
        evaluation_question="Does the creative jump straight into the action with dynamic pacing, visual contrast, and clear narrative beats rather than a slow build-up?",
    ),
    ABCDFeatureSpec(
        feature_id="a_tightly_framed_overall",
        name="Tight Framing & Visual Clarity",
        pillar="ATTENTION",
        weight=1.0,
        first_5s_critical=False,
        description="Close, prominent framing of primary subjects and bright, high-contrast visuals legible on mobile screens.",
        evaluation_question="Are primary subjects tightly framed, brightly lit, and visually clear even on small mobile screens?",
    ),
    ABCDFeatureSpec(
        feature_id="a_has_audio",
        name="Intentional Audio Design",
        pillar="ATTENTION",
        weight=1.0,
        first_5s_critical=True,
        description="Purposeful voiceover, dialogue, music, or SFX reinforcing the story from second one.",
        evaluation_question="Is there deliberate, energetic audio (voiceover, SFX, or music) that reinforces attention from the opening seconds?",
    ),
    ABCDFeatureSpec(
        feature_id="a_has_supers",
        name="Supers (On-Screen Text Overlays)",
        pillar="ATTENTION",
        weight=1.0,
        first_5s_critical=False,
        description="Legible on-screen text overlays emphasizing key messages for sound-off and mobile viewers.",
        evaluation_question="Does the creative include clear, concise on-screen text overlays (supers) that reinforce the core value proposition?",
    ),
    ABCDFeatureSpec(
        feature_id="a_supers_w_audio",
        name="Supers Synchronized with Audio",
        pillar="ATTENTION",
        weight=0.9,
        first_5s_critical=False,
        description="Spoken dialogue or voiceover matches and reinforces the visible on-screen text overlays.",
        evaluation_question="Do the spoken lines / voiceover reinforce and synchronize with the on-screen text overlays without clashing?",
    ),
    # --- BRANDING (5 features) ---
    ABCDFeatureSpec(
        feature_id="b_brand_visualized",
        name="Brand Visualized Overall",
        pillar="BRANDING",
        weight=1.0,
        first_5s_critical=False,
        description="Clear visual presence of the brand logo, name, product, or signature environment.",
        evaluation_question="Is the brand visually recognizable via logo, name, product, or distinctive brand world?",
    ),
    ABCDFeatureSpec(
        feature_id="b_brand_visualized_in_first_5_sec",
        name="Brand Visualized (First 5s)",
        pillar="BRANDING",
        weight=1.5,
        first_5s_critical=True,
        description="Brand logo, product, or iconic IP/world appears prominently within the critical opening 5 seconds.",
        evaluation_question="Does the brand or product visually appear within the first 5 seconds (before the YouTube skip button)?",
    ),
    ABCDFeatureSpec(
        feature_id="b_brand_mention",
        name="Audio Brand Mention",
        pillar="BRANDING",
        weight=1.1,
        first_5s_critical=False,
        description="Brand or product name is spoken aloud clearly in voiceover or dialogue.",
        evaluation_question="Is the brand or campaign name clearly spoken in the voiceover or dialogue?",
    ),
    ABCDFeatureSpec(
        feature_id="b_brand_mention_speech_see_and_say_first_5s",
        name="See & Say Brand Mention (First 5s)",
        pillar="BRANDING",
        weight=1.4,
        first_5s_critical=True,
        description="Brand is simultaneously shown visually AND spoken aloud within the first 5 seconds.",
        evaluation_question="Is the brand both visually shown AND verbally mentioned within the opening 5 seconds?",
    ),
    ABCDFeatureSpec(
        feature_id="b_brand_palette_multiple_brand_elements",
        name="Multiple Brand Elements & Palette",
        pillar="BRANDING",
        weight=0.9,
        first_5s_critical=False,
        description="Uses 2+ distinct brand cues (color palette, sonic cue, logo, packaging, mascot/world) naturally throughout.",
        evaluation_question="Does the creative integrate multiple consistent brand cues (colors, logo, world, sonic identity) rather than a single end-slate?",
    ),
    # --- CONNECTION (2 features) ---
    ABCDFeatureSpec(
        feature_id="c_people_overall",
        name="Human Presence & Relatable Characters",
        pillar="CONNECTION",
        weight=1.2,
        first_5s_critical=False,
        description="Real people, expressive faces, or relatable characters experiencing the product/experience firsthand.",
        evaluation_question="Does the creative feature relatable people/characters with clear emotional reactions connecting viewers to the experience?",
    ),
    ABCDFeatureSpec(
        feature_id="c_casual_language",
        name="Focused, Conversational Language",
        pillar="CONNECTION",
        weight=1.0,
        first_5s_critical=False,
        description="Simple, natural, conversational messaging centered on one clear takeaway without clutter.",
        evaluation_question="Is the script natural, human, and focused on a single memorable message instead of corporate jargon or cluttered claims?",
    ),
    # --- DIRECTION (1 core feature + Shorts extension) ---
    ABCDFeatureSpec(
        feature_id="d_visual_cta",
        name="Clear Call to Action (Visual & Audio)",
        pillar="DIRECTION",
        weight=1.5,
        first_5s_critical=False,
        description="Explicit, unmistakable instruction telling viewers what to do next (e.g., Book Now, Explore, Pre-register) visually and verbally.",
        evaluation_question="Is there a prominent, unambiguous visual and/or spoken Call-to-Action telling viewers exactly what to do next?",
    ),
]

SHORTS_EXTRA_FEATURES: list[ABCDFeatureSpec] = [
    ABCDFeatureSpec(
        feature_id="s_vertical_safe_zone",
        name="9:16 Vertical Framing & Safe Zones",
        pillar="ATTENTION",
        weight=1.0,
        first_5s_critical=True,
        description="Subject and supers stay inside Shorts vertical safe zones (avoiding bottom UI caption bar and right-hand engagement rail).",
        evaluation_question="Are key subjects, logos, and text overlays positioned cleanly in the center safe zone for 9:16 vertical mobile viewing?",
        formats=("9:16",),
    ),
    ABCDFeatureSpec(
        feature_id="s_immediate_2s_hook",
        name="Immediate 2-Second Scroll-Stop Hook",
        pillar="ATTENTION",
        weight=1.3,
        first_5s_critical=True,
        description="Opening 2 seconds deliver an instant visual surprise, motion burst, or direct-to-camera hook to stop thumb-scrolling.",
        evaluation_question="Does the opening 0–2 second window deliver a strong scroll-stopping hook?",
        formats=("9:16",),
    ),
]


def get_features_for_format(aspect_ratio: str) -> list[ABCDFeatureSpec]:
    if aspect_ratio == "9:16":
        return CORE_ABCD_FEATURES + SHORTS_EXTRA_FEATURES
    return list(CORE_ABCD_FEATURES)


def compute_scores(feature_results: list[dict]) -> tuple[int, dict[str, int], str]:
    """Compute weighted overall score (0-100), pillar scores, and verdict."""
    spec_by_id = {f.feature_id: f for f in (CORE_ABCD_FEATURES + SHORTS_EXTRA_FEATURES)}
    status_value = {"PASS": 1.0, "PARTIAL": 0.5, "FAIL": 0.0}

    total_w = 0.0
    earned_w = 0.0
    pillar_totals: dict[str, list[float]] = {
        "ATTENTION": [0.0, 0.0],
        "BRANDING": [0.0, 0.0],
        "CONNECTION": [0.0, 0.0],
        "DIRECTION": [0.0, 0.0],
    }

    for item in feature_results:
        fid = item["feature_id"]
        spec = spec_by_id.get(fid)
        weight = spec.weight if spec else 1.0
        pillar = (spec.pillar if spec else item.get("pillar", "ATTENTION")).upper()
        val = status_value.get(item.get("status", "FAIL").upper(), 0.0)

        total_w += weight
        earned_w += weight * val
        if pillar in pillar_totals:
            pillar_totals[pillar][0] += weight * val
            pillar_totals[pillar][1] += weight

    overall = int(round((earned_w / total_w) * 100)) if total_w > 0 else 0
    pillar_scores = {
        p: (int(round((earned / tot) * 100)) if tot > 0 else 0)
        for p, (earned, tot) in pillar_totals.items()
    }

    if overall >= 80:
        verdict = "READY_FOR_PRODUCTION"
    elif overall >= 60:
        verdict = "NEEDS_TARGETED_FIXES"
    else:
        verdict = "HIGH_RISK_REWORK"

    return overall, pillar_scores, verdict
