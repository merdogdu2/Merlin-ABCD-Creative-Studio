"""High-fidelity reactive Demo Mode engine for instant pitch dry-runs.

Analyzes actual user script/storyboard/scene text dynamically so applying AI fixes
or patching Veo prompts visibly improves ABCD scores across iterations.
"""

from __future__ import annotations

import re
from typing import Optional

from backend.abcd_rubric import compute_scores, get_features_for_format
from backend.config import estimate_veo_cost
from backend.schemas import (
    ABCDFeatureResult,
    AssessVideoRequest,
    AssessVideoResponse,
    AuditConceptRequest,
    AuditConceptResponse,
    FixConceptGapRequest,
    FixConceptGapResponse,
    PlanRemediatedScenesRequest,
    PlanRemediatedScenesResponse,
    ScenePlan,
)


# Fictional, hygiene-safe sample campaigns for 1-click demos
DEMO_PRESETS: list[dict] = [
    {
        "id": "theme-park-launch",
        "label": "Theme Park 2027 World Launch (16:9 In-Stream)",
        "campaign_name": "Aurora Park — SkyRealm 2027 Launch",
        "brand_name": "Aurora Park",
        "objective": "Awareness",
        "aspect_ratio": "16:9",
        "target_duration_seconds": 18,
        "script_text": (
            "[00:00-00:06] Slow wide aerial drone shot gliding peacefully over misty pine trees at sunrise. "
            "Ambient orchestral music slowly fades in. No voiceover yet.\n"
            "[00:06-00:12] A family walks through glowing floating-island archways as mechanical sky-ships drift overhead. "
            "Narrator (formal): 'An unprecedented paradigm shift in immersive family entertainment awaits discerning guests.'\n"
            "[00:12-00:18] Rollercoaster launches through a cloud tunnel. Logo appears briefly at the very end: 'Opening Summer 2027'."
        ),
        "storyboard_notes": (
            "Frame 1: Wide scenic forest sunrise establishing shot.\n"
            "Frame 2: Mid-shot of family looking up in awe at floating sky-island coaster.\n"
            "Frame 3: Fast coaster plunge + end card with Summer 2027."
        ),
    },
    {
        "id": "shorts-beverage",
        "label": "Sparkling Energy Launch (9:16 YouTube Shorts)",
        "campaign_name": "Velora Spark — Citrus Burst",
        "brand_name": "Velora Spark",
        "objective": "Action",
        "aspect_ratio": "9:16",
        "target_duration_seconds": 16,
        "script_text": (
            "[00:00-00:04] Extreme close-up of an ice-cold Velora Spark can cracking open with crisp fizz SFX. "
            "Creator holds can up to camera smiling: 'Meet Velora Spark — your 3pm slump killer!' Super: 'VELORA SPARK · ZERO SUGAR'.\n"
            "[00:04-00:10] Quick-cut montage of creator skateboarding and laughing with friends while sipping bright citrus Velora Spark. "
            "Super: 'REAL YUZU + CLEAN CAFFEINE'.\n"
            "[00:10-00:16] Close-up pour over ice, creator points to screen: 'Tap below to grab your starter pack today!' "
            "End card CTA: 'SHOP NOW · 20% OFF'."
        ),
        "storyboard_notes": (
            "Frame 1: Tight vertical close-up, can center-frame inside Shorts safe zone.\n"
            "Frame 2: Energetic handheld shots, bright high-contrast daylight.\n"
            "Frame 3: Bold centered CTA overlay above Shorts bottom caption bar."
        ),
    },
]


def _contains_any(text: str, keywords: list[str]) -> bool:
    t = text.lower()
    return any(k in t for k in keywords)


def _split_first_5s(text: str) -> str:
    """Extract the opening beat (roughly the first 35% or first [00:00-...] line)."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return text
    first_chunk = lines[0]
    if len(first_chunk) < 60 and len(lines) > 1:
        first_chunk += " " + lines[1]
    return first_chunk


def _build_scene_plans(req: AuditConceptRequest) -> list[ScenePlan]:
    """Split script/storyboard into 3 (12-22s) or 5 (30s) Veo 3.1 scene cards."""
    raw_lines = [ln.strip() for ln in req.script_text.splitlines() if ln.strip()]
    is_30s = req.target_duration_seconds >= 26
    num_scenes = 5 if is_30s else 3

    if is_30s:
        durs = [6, 6, 6, 6, 6]
        titles = [
            "Opening Hook (0–5s Window)",
            "Brand World & Setup",
            "Core Experience & Connection",
            "Emotional Peak & Momentum",
            "Climax & Direction CTA",
        ]
        abcd_tags = [
            ["Attention · Hook", "Branding · First 5s"],
            ["Branding · Palette", "Attention · Framing"],
            ["Connection · People", "Attention · Supers"],
            ["Connection · Story", "Branding · Recall"],
            ["Direction · CTA", "Branding · Lockup"],
        ]
        if len(raw_lines) >= 5:
            chunks = [
                raw_lines[0],
                raw_lines[1],
                raw_lines[2],
                " ".join(raw_lines[3:-1]),
                raw_lines[-1],
            ]
        elif len(raw_lines) > 1:
            chunks = list(raw_lines)
            defaults = [
                f"Opening hook for {req.campaign_name}: {req.script_text[:160]}",
                f"Brand world reveal introducing {req.brand_name} signature identity.",
                f"Relatable people experiencing {req.brand_name} with bright reactions.",
                f"Escalating excitement and key product/experience proof beat.",
                f"High-energy finale with prominent {req.brand_name} logo and clear Call to Action.",
            ]
            while len(chunks) < 5:
                chunks.append(defaults[len(chunks)])
        else:
            chunks = [
                f"Opening hook for {req.campaign_name}: {req.script_text[:160]}",
                f"Brand world reveal introducing {req.brand_name} signature identity.",
                f"Core experience beat showing relatable people enjoying {req.brand_name}.",
                f"High-energy emotional payoff showcasing {req.brand_name} highlights.",
                f"Climax finale with prominent {req.brand_name} logo and clear Call to Action.",
            ]
    else:
        if len(raw_lines) >= 3:
            chunks = [raw_lines[0], " ".join(raw_lines[1:-1]), raw_lines[-1]]
        elif len(raw_lines) == 2:
            chunks = [raw_lines[0], raw_lines[1], f"Closing hero shot featuring {req.brand_name} and call to action."]
        else:
            chunks = [
                f"Opening hook for {req.campaign_name}: {req.script_text[:180]}",
                f"Core experience beat showing relatable people enjoying {req.brand_name}.",
                f"High-energy finale with prominent {req.brand_name} logo and clear Call to Action.",
            ]

        if req.target_duration_seconds <= 14:
            durs = [4, 4, 4]
        elif req.target_duration_seconds <= 18:
            durs = [6, 6, 6]
        else:
            durs = [6, 8, 8]

        titles = ["Opening Hook (0–5s Window)", "Core Experience & Connection", "Climax & Direction CTA"]
        abcd_tags = [
            ["Attention · Hook", "Branding · First 5s"],
            ["Connection · People", "Attention · Supers"],
            ["Direction · CTA", "Branding · Lockup"],
        ]

    scenes: list[ScenePlan] = []
    t_cursor = 0
    for idx in range(num_scenes):
        dur = durs[idx]
        t_start, t_end = t_cursor, t_cursor + dur
        t_cursor = t_end
        chunk_clean = re.sub(r"^\[[^\]]+\]\s*", "", chunks[idx]).strip()

        # Extract any explicit Super mentioned in the chunk
        super_match = re.search(r"super:\s*['\"]([^'\"]+)['\"]", chunk_clean, flags=re.IGNORECASE)
        cta_match = re.search(r"cta:\s*['\"]([^'\"]+)['\"]", chunk_clean, flags=re.IGNORECASE)
        super_text = super_match.group(1) if super_match else (cta_match.group(1) if cta_match else "")

        # Extract VO/audio cue or create sensible default
        if "no voiceover" in chunk_clean.lower():
            audio_dir = "Ambient orchestral swell, no voiceover."
        elif "'" in chunk_clean or '"' in chunk_clean:
            audio_dir = "Energetic SFX + dialogue/voiceover matching scene beat."
        else:
            audio_dir = f"Upbeat sound design + crisp voiceover supporting {titles[idx].lower()}."

        ref_img = req.storyboard_image_urls[idx] if idx < len(req.storyboard_image_urls) else None

        veo_prompt = (
            f"Cinematic {req.aspect_ratio} commercial shot for {req.brand_name}. "
            f"{chunk_clean} "
            f"Natural lighting, crisp 24fps film motion, clean framing."
        )

        scenes.append(
            ScenePlan(
                scene_number=idx + 1,
                title=titles[idx],
                time_range=f"00:{t_start:02d}–00:{t_end:02d}",
                duration_seconds=dur,
                visual_description=chunk_clean,
                veo_prompt=veo_prompt,
                audio_direction=audio_dir,
                on_screen_super=super_text,
                abcd_focus=abcd_tags[idx],
                reference_image_url=ref_img,
            )
        )
    return scenes


def _evaluate_text_against_abcd(
    full_text: str,
    first_5s_text: str,
    supers_text: str,
    brand_name: str,
    aspect_ratio: str,
    objective: str,
) -> list[ABCDFeatureResult]:
    """Deterministic, genuinely text-responsive evaluation across all ABCD features."""
    specs = get_features_for_format(aspect_ratio)
    brand_l = brand_name.lower().strip()
    full_l = full_text.lower()
    first_l = first_5s_text.lower()
    supers_l = supers_text.lower()

    results: list[ABCDFeatureResult] = []
    for spec in specs:
        fid = spec.feature_id
        status = "PASS"
        ts = "00:00–00:18"
        evidence = ""
        rec = "Strong execution — maintain in final shoot."
        target_scene: Optional[int] = None
        prompt_patch: Optional[str] = None
        super_patch: Optional[str] = None

        if fid == "a_heartbeat_story_arc":
            ts = "00:00–00:05"
            slow_intro = _contains_any(first_l, ["slow", "peacefully", "slowly fades", "establishing shot", "quietly"])
            fast_hook = _contains_any(first_l, ["close-up", "burst", "launch", "cracking", "crash", "fast", "dynamic", "immediate", "zoom", "action"])
            if slow_intro and not fast_hook:
                status = "FAIL"
                evidence = "Opening 5s starts with a slow scenic build-up before action begins — high YouTube skip risk."
                rec = "Cut the slow establishing shot; open immediately on kinetic action or a close-up reaction inside 00:00–00:02."
                target_scene = 1
                prompt_patch = f"Dynamic rapid-cut opening hook: camera bursts straight into exhilarating {brand_name} action at 00:00 with high-contrast lighting and energetic motion, skipping slow establishing shots."
            elif fast_hook:
                status = "PASS"
                evidence = "Opens directly on high-energy motion/action in the first seconds with clear narrative momentum."
            else:
                status = "PARTIAL"
                evidence = "Narrative arc is present, but opening beat pacing could be tighter in the first 3 seconds."
                rec = "Add a sharper visual cut or kinetic camera movement at 00:01–00:03."
                target_scene = 1
                prompt_patch = f"Tighter quick-cut opening with immediate kinetic movement and bright visual hook in the first 2 seconds."

        elif fid == "a_tightly_framed_overall":
            ts = "00:02–00:12"
            has_tight = _contains_any(full_l, ["close-up", "tight", "portrait", "bright", "vibrant", "high-contrast"])
            wide_only = _contains_any(first_l, ["wide aerial", "distant", "misty"]) and not has_tight
            if wide_only:
                status = "PARTIAL"
                evidence = "Heavy reliance on wide/misty establishing frames reduces mobile screen legibility."
                rec = "Anchor key moments with tight close-ups of faces and hero elements in bright, high-contrast lighting."
                target_scene = 1
                prompt_patch = "Use bright, high-contrast daylight and tight close-up framing on hero subjects and expressive faces for mobile clarity."
            else:
                status = "PASS"
                evidence = "Tight framing and crisp subject focus read cleanly on both desktop and mobile viewports."

        elif fid == "a_has_audio":
            ts = "00:00–00:05"
            no_vo = _contains_any(first_l, ["no voiceover", "silent", "no audio", "quiet"])
            if no_vo:
                status = "PARTIAL"
                evidence = "Opening 5 seconds lack voiceover or punchy SFX hook — relies only on soft ambient music."
                rec = "Bring voiceover or a signature sonic hook right into 00:00–00:02."
                target_scene = 1
                prompt_patch = f"Audio starts immediately at 00:00 with punchy SFX and energetic upbeat voiceover introducing {brand_name}."
            else:
                status = "PASS"
                evidence = "Purposeful voiceover, SFX, and energetic audio track support the visuals from second one."

        elif fid == "a_has_supers":
            ts = "00:03–00:16"
            has_supers = bool(supers_l.strip()) or _contains_any(full_l, ["super:", "text overlay", "on-screen text", "headline"])
            if not has_supers:
                status = "FAIL"
                evidence = "No on-screen text overlays (supers) detected to reinforce the message for sound-off mobile viewers."
                rec = "Add concise 3–5 word bold supers on key beats (opening hook + end-frame takeaway)."
                target_scene = 1
                super_patch = f"{brand_name.upper()} · NEW FOR 2027"
            else:
                status = "PASS"
                evidence = "Clear on-screen text supers reinforce key messages across the ad."

        elif fid == "a_supers_w_audio":
            ts = "00:04–00:14"
            has_supers = bool(supers_l.strip()) or _contains_any(full_l, ["super:", "text overlay"])
            no_vo = _contains_any(first_l, ["no voiceover"])
            if not has_supers or no_vo:
                status = "FAIL" if not has_supers else "PARTIAL"
                evidence = "Supers and spoken voiceover are not yet synchronized to reinforce the same key phrase."
                rec = "Align on-screen supers with the exact spoken hook and closing CTA voiceover."
                target_scene = 2
                super_patch = f"EXPERIENCE {brand_name.upper()}"
            else:
                status = "PASS"
                evidence = "Spoken dialogue/VO directly echoes the visible on-screen text overlays."

        elif fid == "b_brand_visualized":
            ts = "00:00–00:18"
            if brand_l in full_l or _contains_any(full_l, ["logo", "brand", "packshot", "signage"]):
                status = "PASS"
                evidence = f"Visual presence of {brand_name} (logo/signage/environment) is confirmed in the creative."
            else:
                status = "FAIL"
                evidence = f"No clear visual appearance of {brand_name} logo or branded asset detected."
                rec = f"Integrate {brand_name} logo or unmistakable branded environment naturally into Scene 1 and Scene 3."
                target_scene = 1
                prompt_patch = f"Prominently display the {brand_name} archway logo and branded colors in-frame."

        elif fid == "b_brand_visualized_in_first_5_sec":
            ts = "00:00–00:05"
            brand_early = (brand_l and brand_l in first_l) or _contains_any(first_l, ["logo", "branded archway", "brand badge", "brand sign", "can"])
            if brand_early:
                status = "PASS"
                evidence = f"{brand_name} visual identity appears clearly inside the critical 00:00–00:05 pre-skip window."
            else:
                status = "FAIL"
                evidence = f"{brand_name} does not appear visually until after 00:05 (missed before the YouTube Skip button)."
                rec = f"Introduce {brand_name} logo, iconic entrance, or product naturally in Scene 1 (00:00–00:04)."
                target_scene = 1
                prompt_patch = f"Within the first 3 seconds, showcase the iconic {brand_name} branded entrance sign and colors clearly in bright daylight."
                super_patch = f"{brand_name.upper()} · OPENING 2027"

        elif fid == "b_brand_mention":
            ts = "00:02–00:15"
            spoken_brand = (brand_l and brand_l in full_l and not _contains_any(full_l, ["no voiceover"])) or _contains_any(full_l, ["voiceover says", "narrator", "meet ", "welcome to "])
            if brand_l and brand_l in full_l and _contains_any(full_l, ["voiceover", "narrator", "says", "meet", "welcome", "audio"]):
                status = "PASS"
                evidence = f"{brand_name} is explicitly mentioned in spoken audio/voiceover."
            else:
                status = "PARTIAL"
                evidence = f"Spoken mention of {brand_name} is absent or unclear in the audio track."
                rec = f"Have the voiceover explicitly say '{brand_name}' clearly."
                target_scene = 1
                prompt_patch = f"Voiceover enthusiastically says: Welcome to {brand_name}!"

        elif fid == "b_brand_mention_speech_see_and_say_first_5s":
            ts = "00:00–00:05"
            brand_early = (brand_l and brand_l in first_l) or _contains_any(first_l, ["logo", "branded"])
            spoken_early = not _contains_any(first_l, ["no voiceover"]) and _contains_any(first_l, ["says", "meet", "welcome", "voiceover", "spoken", "audio:"])
            if brand_early and spoken_early:
                status = "PASS"
                evidence = f"Strong 'See & Say': {brand_name} is both shown visually and spoken aloud within 00:00–00:05."
            else:
                status = "FAIL"
                evidence = f"Missing 'See & Say' in the opening 5 seconds — viewers who skip at 5s won't recall {brand_name}."
                rec = f"Pair an immediate visual of {brand_name} with a spoken mention ('Welcome to {brand_name}!') inside 00:00–00:04."
                target_scene = 1
                prompt_patch = f"Show {brand_name} logo prominently in the first 3 seconds while upbeat voiceover says: Welcome to {brand_name}!"

        elif fid == "b_brand_palette_multiple_brand_elements":
            ts = "00:00–00:18"
            cues = sum([
                brand_l in full_l,
                _contains_any(full_l, ["logo", "sign", "archway", "can", "pack"]),
                _contains_any(full_l, ["color", "palette", "glowing", "citrus", "world", "sonic", "jingle"]),
            ])
            if cues >= 2:
                status = "PASS"
                evidence = "Multiple brand touchpoints (visual identity, environment/product cues, color world) reinforce recall."
            else:
                status = "PARTIAL"
                evidence = "Relies heavily on a single end-card logo rather than weaving brand palette & sonic cues throughout."
                rec = f"Thread {brand_name}'s signature color palette and visual motifs across Scenes 1–3."
                target_scene = 2
                prompt_patch = f"Incorporate {brand_name}'s signature brand color palette and iconic motifs throughout the environment."

        elif fid == "c_people_overall":
            ts = "00:04–00:12"
            has_people = _contains_any(full_l, ["family", "kids", "friends", "creator", "smiling", "laughing", "people", "guests", "face", "awe", "person"])
            if has_people:
                status = "PASS"
                evidence = "Features relatable human characters with visible emotional reactions experiencing the brand."
            else:
                status = "FAIL"
                evidence = "No relatable people or human reactions detected — risks feeling cold or purely CG."
                rec = "Feature close-up human joy/wonder reactions in Scene 2 to anchor emotional connection."
                target_scene = 2
                prompt_patch = "Close-up of a delighted family smiling and cheering together as they experience the attraction firsthand."

        elif fid == "c_casual_language":
            ts = "00:06–00:14"
            stiff = _contains_any(full_l, ["paradigm shift", "discerning", "unprecedented", "synergy", "leverage", "formal"])
            if stiff:
                status = "FAIL"
                evidence = "Script copy uses stiff, corporate phrasing ('unprecedented paradigm shift... discerning guests')."
                rec = "Rewrite voiceover into warm, conversational everyday speech focused on one exciting benefit."
                target_scene = 2
                prompt_patch = f"Warm, conversational voiceover: Ready for the biggest adventure of summer 2027 at {brand_name}?"
            else:
                status = "PASS"
                evidence = "Natural, energetic, conversational tone keeps focus on a single clear takeaway."

        elif fid == "d_visual_cta":
            ts = "00:12–00:18"
            has_cta = _contains_any(full_l, ["book now", "shop now", "tap below", "pre-register", "sign up", "learn more", "get tickets", "visit ", "cta", "reserve"])
            if has_cta:
                status = "PASS"
                evidence = f"Clear, unmistakable Call-to-Action guides viewers on what to do next for {objective}."
            else:
                status = "FAIL"
                evidence = "Ending only shows a passive date ('Opening Summer 2027') with no explicit viewer Call-to-Action."
                rec = "Add a bold visual + spoken CTA end card (e.g., 'Pre-Register for Early Tickets Today' or 'Book Your 2027 Pass')."
                target_scene = 3
                prompt_patch = f"Bold finale end-frame with {brand_name} logo, energetic voiceover saying: Pre-register now for early access tickets!"
                super_patch = "PRE-REGISTER NOW · EARLY ACCESS"

        elif fid == "s_vertical_safe_zone":
            ts = "00:00–00:16"
            if _contains_any(full_l, ["safe zone", "center", "vertical", "9:16"]):
                status = "PASS"
                evidence = "Vertical composition respects Shorts safe zones (clear of bottom caption & right engagement icons)."
            else:
                status = "PARTIAL"
                evidence = "Ensure supers and logo sit in the central 60% vertical safe zone for YouTube Shorts."
                rec = "Keep key subjects and text overlays centered away from the bottom 20% Shorts UI."
                target_scene = 1

        elif fid == "s_immediate_2s_hook":
            ts = "00:00–00:02"
            if _contains_any(first_l, ["extreme close-up", "burst", "cracking", "immediate", "00:00", "hook", "dynamic"]):
                status = "PASS"
                evidence = "Strong 0–2s visual & auditory burst stops thumb scrolling immediately."
            else:
                status = "FAIL"
                evidence = "Opening 2 seconds lack an immediate thumb-stopping visual surprise."
                rec = "Start mid-motion on a bright extreme close-up in the very first second."
                target_scene = 1
                prompt_patch = "Immediate 0-2s thumb-stopping extreme close-up burst with crisp SFX."

        results.append(
            ABCDFeatureResult(
                feature_id=spec.feature_id,
                name=spec.name,
                pillar=spec.pillar,  # type: ignore[arg-type]
                status=status,  # type: ignore[arg-type]
                first_5s_critical=spec.first_5s_critical,
                timestamp=ts,
                evidence=evidence,
                recommendation=rec,
                target_scene_number=target_scene,
                suggested_prompt_patch=prompt_patch,
                suggested_super_patch=super_patch,
            )
        )
    return results


def demo_audit_concept(req: AuditConceptRequest, project_id: str) -> AuditConceptResponse:
    scenes = _build_scene_plans(req)
    full_text = f"{req.script_text}\n{req.storyboard_notes}"
    first_5s = _split_first_5s(req.script_text)
    supers_text = " ".join(s.on_screen_super for s in scenes)

    features = _evaluate_text_against_abcd(
        full_text=full_text,
        first_5s_text=first_5s,
        supers_text=supers_text,
        brand_name=req.brand_name,
        aspect_ratio=req.aspect_ratio,
        objective=req.objective,
    )
    overall, pillar_scores, verdict = compute_scores([f.model_dump() for f in features])

    fails = [f for f in features if f.status == "FAIL"]
    partials = [f for f in features if f.status == "PARTIAL"]
    top_fixes = [f"[{f.pillar}] {f.name}: {f.recommendation}" for f in (fails + partials)[:4]]
    if not top_fixes:
        top_fixes = ["All core ABCD criteria look strong — proceed to Veo 3.1 animatic generation to validate real pacing & audio."]

    if req.target_duration_seconds >= 26:
        improved_script = (
            f"[00:00-00:06] Dynamic close-up burst straight into the action at {req.brand_name} — bright high-contrast daylight, "
            f"prominent {req.brand_name} entrance logo visible at 00:02. Energetic SFX + upbeat voiceover: "
            f"'Welcome to {req.brand_name} — the adventure you have been waiting for!' Super: '{req.brand_name.upper()} · NEW'.\n"
            f"[00:06-00:12] Tight close-ups of our hero character and delighted families smiling inside {req.brand_name}'s signature color world. "
            f"Voiceover: 'Every corner is packed with pure wonder.' Super: 'STEP INSIDE THE MAGIC'.\n"
            f"[00:12-00:18] Fast-paced heartbeat montage of rides, laughter, and iconic {req.brand_name} landmarks with signature sonic sting. "
            f"Voiceover: 'Built for big thrills and unforgettable memories together.'\n"
            f"[00:18-00:24] Emotional hero payoff close-up of kids and parents cheering as the flagship experience launches. "
            f"Super: 'UNFORGETTABLE MOMENTS'.\n"
            f"[00:24-00:30] High-energy climax lockup featuring {req.brand_name} logo. "
            f"Voiceover: 'Book now and plan your visit today!' CTA: 'BOOK NOW · {req.brand_name.upper()}'."
        )
        improved_storyboard_notes = (
            f"Frame 1 (0–6s): Bright, high-contrast tight close-up action opening with {req.brand_name} logo & palette inside 00:00–00:03.\n"
            f"Frame 2 (6–12s): Consistent hero character & brand world showcase in daylight.\n"
            f"Frame 3 (12–18s): Tight expressive close-ups of smiling families reacting with awe.\n"
            f"Frame 4 (18–24s): Fast kinetic montage building to emotional peak.\n"
            f"Frame 5 (24–30s): Prominent {req.brand_name} lockup + bold centered CTA super ('BOOK NOW')."
        )
    else:
        improved_script = (
            f"[00:00-00:06] Dynamic close-up burst straight into the action at {req.brand_name} — bright high-contrast daylight, "
            f"prominent {req.brand_name} entrance logo visible at 00:02. Energetic SFX + upbeat voiceover: "
            f"'Welcome to {req.brand_name} — the adventure you have been waiting for!' Super: '{req.brand_name.upper()} · OPENING 2027'.\n"
            f"[00:06-00:12] Tight close-ups of delighted families and friends smiling and cheering inside {req.brand_name}'s signature world. "
            f"Conversational voiceover: 'Step inside, soar higher, and make unforgettable memories together.' Super: 'BUILT FOR BIG ADVENTURES'.\n"
            f"[00:12-00:18] High-energy climax plunging into the hero finale with {req.brand_name} logo lockup. "
            f"Voiceover: 'Pre-register now for early access tickets!' CTA: 'PRE-REGISTER NOW · EARLY ACCESS'."
        )
        improved_storyboard_notes = (
            f"Frame 1: Bright, high-contrast tight close-up action opening with {req.brand_name} logo & brand palette visible inside 00:00–00:03.\n"
            f"Frame 2: Tight expressive close-ups of smiling families/characters inside {req.brand_name}'s signature color world & sonic identity.\n"
            f"Frame 3: High-energy climax + prominent {req.brand_name} lockup and bold centered CTA super ('PRE-REGISTER NOW · EARLY ACCESS')."
        )

    total_secs = sum(s.duration_seconds for s in scenes)
    cost = estimate_veo_cost(req.veo_model, total_secs, resolution="720p")

    if verdict == "READY_FOR_PRODUCTION":
        summary = (
            f"{req.campaign_name} scores {overall}/100 against Google's ABCD 2.0 rubric — strong opening hook, "
            f"early {req.brand_name} branding, and clear direction. Ready to generate a Veo 3.1 animatic for final validation."
        )
    else:
        summary = (
            f"{req.campaign_name} scores {overall}/100 pre-production. Fixing {len(fails)} high-impact ABCD gaps "
            f"(especially the 0–5s hook/branding window and explicit CTA) before filming will prevent costly post-shoot re-edits."
        )

    return AuditConceptResponse(
        project_id=project_id,
        mode_used="demo",
        model_used="demo-abcd-evaluator (simulated Gemini 4 Argon)",
        overall_score=overall,
        verdict=verdict,  # type: ignore[arg-type]
        pillar_scores=pillar_scores,
        executive_summary=summary,
        top_priority_fixes=top_fixes,
        features=features,
        scenes=scenes,
        improved_script=improved_script,
        improved_storyboard_notes=improved_storyboard_notes,
        estimated_veo_cost_usd=cost,
    )


def demo_fix_concept_gap(req: FixConceptGapRequest) -> FixConceptGapResponse:
    """Surgically patch script_text and storyboard_notes in Demo Mode for one specific ABCD feature."""
    fid = req.feature.feature_id
    brand = req.brand_name.strip() or "Brand"
    lines = [ln for ln in req.script_text.splitlines() if ln.strip()] or [req.script_text]
    notes = req.storyboard_notes.strip()
    summary = f"Applied targeted fix for {req.feature.name}."

    if fid in ("a_heartbeat_story_arc", "s_immediate_2s_hook"):
        lines[0] = (
            f"[00:00-00:06] Dynamic rapid-cut close-up action burst straight into {brand} in bright daylight "
            f"(skipping slow establishing intro)."
        )
        notes = re.sub(r"(?i)frame 1:[^\n]*", f"Frame 1: Immediate high-energy close-up action hook inside {brand}.", notes) if "frame 1:" in notes.lower() else (f"Frame 1: Immediate high-energy close-up action hook inside {brand}.\n" + notes).strip()
        summary = "Replaced slow opening in Scene 1 & Frame 1 notes with an immediate dynamic action hook."
    elif fid == "a_tightly_framed_overall":
        lines[0] = lines[0] + " Tight close-up framing in bright, high-contrast daylight for mobile clarity."
        notes = re.sub(r"(?i)wide scenic[^\n.]*", "Tight bright high-contrast close-up framing", notes)
        summary = "Upgraded framing to bright, high-contrast tight close-ups across script and storyboard notes."
    elif fid == "a_has_audio":
        lines[0] = re.sub(r"(?i)no voiceover[^.]*\.?", "", lines[0]).strip() + f" Energetic SFX at 00:00 + upbeat voiceover introducing {brand}."
        summary = "Added immediate 00:00 SFX and energetic opening voiceover."
    elif fid in ("a_has_supers", "a_supers_w_audio"):
        lines[0] = lines[0].rstrip() + f" Super: '{brand.upper()} · OPENING 2027'."
        if len(lines) > 1:
            lines[1] = lines[1].rstrip() + f" Super: 'EXPERIENCE {brand.upper()}'."
        summary = "Added synchronized on-screen text supers aligned with voiceover beats."
    elif fid in ("b_brand_visualized", "b_brand_visualized_in_first_5_sec", "b_brand_mention", "b_brand_mention_speech_see_and_say_first_5s"):
        lines[0] = re.sub(r"(?i)no voiceover[^.]*\.?", "", lines[0]).strip() + f" Prominent {brand} logo visible at 00:02 while upbeat voiceover says: 'Welcome to {brand}!'."
        notes = (notes + f"\nBrand Cue: Show {brand} logo prominently in Frame 1 (00:00–00:04).").strip()
        summary = f"Added visual {brand} logo + spoken See & Say brand mention inside 00:00–00:05."
    elif fid == "b_brand_palette_multiple_brand_elements":
        notes = (notes + f"\nBrand Identity: Consistent {brand} signature color palette, visual motifs, and sonic jingle across Frames 1–3.").strip()
        lines[-1] = lines[-1].rstrip() + f" Signature {brand} color palette & sonic sting."
        summary = f"Added consistent {brand} color palette and sonic identity across all frames."
    elif fid == "c_people_overall":
        idx = 1 if len(lines) > 1 else 0
        lines[idx] = lines[idx].rstrip() + " Tight close-up of a delighted family smiling and cheering together."
        summary = "Added relatable human close-up reactions in Scene 2."
    elif fid == "c_casual_language":
        joined = "\n".join(lines)
        joined = re.sub(r"(?i)narrator \(formal\):[^\n]+", f"Warm conversational voiceover: 'Ready for the biggest adventure of 2027 at {brand}?'", joined)
        lines = joined.splitlines()
        summary = "Replaced formal corporate copy with warm, conversational voiceover."
    elif fid == "d_visual_cta":
        lines[-1] = lines[-1].rstrip() + f" Upbeat voiceover: 'Pre-register now for early tickets!' CTA: 'PRE-REGISTER NOW · {brand.upper()}'."
        notes = (notes + "\nFrame 3 CTA: Bold centered Call-to-Action end card ('PRE-REGISTER NOW').").strip()
        summary = "Added explicit visual and spoken Call-to-Action in Scene 3."
    else:
        lines[0] = lines[0].rstrip() + f" ({req.feature.recommendation})"
        notes = (notes + f"\nFix: {req.feature.recommendation}").strip()

    return FixConceptGapResponse(
        mode_used="demo",
        updated_script="\n".join(lines),
        updated_storyboard_notes=notes,
        change_summary=summary,
    )


def demo_assess_video(req: AssessVideoRequest, previous_score: Optional[int] = None) -> AssessVideoResponse:
    # Assemble full text from actual generated scenes (reflects any prompt/super patches!)
    scene_texts = []
    supers_list = []
    first_5s_parts = []
    for s in req.scenes:
        block = f"{s.title} {s.visual_description} {s.veo_prompt} Audio: {s.audio_direction}"
        if s.on_screen_super:
            block += f" Super: '{s.on_screen_super}'"
            supers_list.append(s.on_screen_super)
        scene_texts.append(block)
        if s.scene_number == 1:
            first_5s_parts.append(block)

    full_text = "\n".join(scene_texts) if scene_texts else f"Uploaded video for {req.campaign_name} ({req.brand_name})."
    first_5s = "\n".join(first_5s_parts) if first_5s_parts else full_text

    features = _evaluate_text_against_abcd(
        full_text=full_text,
        first_5s_text=first_5s,
        supers_text=" ".join(supers_list),
        brand_name=req.brand_name,
        aspect_ratio=req.aspect_ratio,
        objective=req.objective,
    )
    overall, pillar_scores, verdict = compute_scores([f.model_dump() for f in features])

    fails = [f for f in features if f.status == "FAIL"]
    delta_txt = ""
    if previous_score is not None:
        diff = overall - previous_score
        sign = "+" if diff >= 0 else ""
        delta_txt = f" ({sign}{diff} pts vs Iteration {max(1, req.iteration - 1)})"

    if verdict == "READY_FOR_PRODUCTION":
        summary = (
            f"Iteration #{req.iteration} animatic passes YouTube ABCDs Detector at {overall}/100{delta_txt}. "
            f"Attention, early 0–5s branding, human connection, and CTA are all verified."
        )
        readiness = "Green-light for full video production. Share this animatic and timestamped scorecard with your creative agency."
    else:
        summary = (
            f"Iteration #{req.iteration} animatic scored {overall}/100{delta_txt} with {len(fails)} failed ABCD checks. "
            f"Use the 1-click 'Patch Scene & Re-generate' buttons below to fix only the failing scene(s) before green-lighting shoot budget."
        )
        readiness = "Hold full production spend. Re-generate only the flagged 4–6s scene(s) in Stage 2 (~$0.60/scene on Veo 3.1 Fast) and re-score."

    return AssessVideoResponse(
        project_id=req.project_id,
        iteration=req.iteration,
        mode_used="demo",
        model_used="demo-abcds-detector (simulated Vertex AI Multimodal)",
        overall_score=overall,
        verdict=verdict,  # type: ignore[arg-type]
        pillar_scores=pillar_scores,
        executive_summary=summary,
        production_readiness_note=readiness,
        features=features,
        previous_score=previous_score,
    )


def demo_plan_remediated_scenes(
    req: PlanRemediatedScenesRequest,
    detected_aspect: str,
) -> PlanRemediatedScenesResponse:
    """Build 3 ABCD-optimized scenes incorporating all FAIL/PARTIAL recommendations in Demo Mode."""
    brand = req.brand_name.strip() or "Your Brand"
    issues = [f for f in req.features if f.status != "PASS"]
    custom_notes = (req.custom_instructions or "").strip()
    fixes_summary = [f"Fixed [{f.pillar}] {f.name}" for f in issues[:5]] or [
        "Bright immediate 0–5s hook + See & Say branding",
        "Relatable human close-ups + conversational voiceover",
        "Explicit visual & spoken Call-to-Action end card",
    ]
    if custom_notes:
        fixes_summary.insert(0, f"Applied custom director notes: {custom_notes[:120]}")
    custom_suffix = f" Director note: {custom_notes}" if custom_notes else ""

    scenes = [
        ScenePlan(
            scene_number=1,
            title="Upgraded Opening Hook (0–5s)",
            time_range="00:00–00:06",
            duration_seconds=6,
            visual_description=f"Bright, high-contrast immediate close-up action opening showcasing {brand} logo in the first 2 seconds.",
            veo_prompt=(
                f"Dynamic rapid-cut {detected_aspect} commercial hook in bright high-contrast daylight: "
                f"immediate kinetic action showcasing {brand} branded logo and signature colors in frame within 00:00–00:03. "
                f"Tight framing for mobile clarity, energetic camera movement. Voiceover says: Welcome to {brand} — feel the magic right now!"
                f"{custom_suffix}"
            ),
            audio_direction=f"Punchy SFX at 00:00 + upbeat voiceover says: Welcome to {brand}!",
            on_screen_super=f"{brand.upper()} · DISCOVER NOW",
            abcd_focus=["Attention · 0-5s Hook", "Branding · See & Say"],
        ),
        ScenePlan(
            scene_number=2,
            title="Human Connection & Synced Supers",
            time_range="00:06–00:12",
            duration_seconds=6,
            visual_description=f"Tight close-ups of delighted people smiling and reacting with awe inside {brand}'s signature palette.",
            veo_prompt=(
                f"Bright tight close-up {detected_aspect} shot of relatable smiling families and friends cheering together "
                f"while experiencing {brand} in signature brand colors. Warm, conversational voiceover says: "
                f"Built for unforgettable moments you will want to share."
            ),
            audio_direction=f"Warm conversational voiceover synced with super + uplifting music build.",
            on_screen_super=f"EXPERIENCE {brand.upper()}",
            abcd_focus=["Connection · People", "Attention · Synced Supers"],
        ),
        ScenePlan(
            scene_number=3,
            title="Hero Climax & Explicit CTA",
            time_range="00:12–00:18",
            duration_seconds=6,
            visual_description=f"High-energy finale with prominent {brand} logo lockup and clear visual + spoken Call to Action.",
            veo_prompt=(
                f"High-energy {detected_aspect} finale shot with vibrant lighting, prominent {brand} brand logo lockup "
                f"centered inside safe zone. Energetic voiceover says: Book now and explore {brand} today!"
            ),
            audio_direction=f"Energetic voiceover says: Book now and explore {brand} today! Clean sonic brand sting.",
            on_screen_super=f"EXPLORE {brand.upper()} · BOOK NOW",
            abcd_focus=["Direction · Clear CTA", "Branding · Lockup"],
        ),
    ]

    cost = estimate_veo_cost(req.veo_model, 18, resolution="720p")
    return PlanRemediatedScenesResponse(
        project_id=req.project_id,
        mode_used="demo",
        model_used="demo-remediation-planner (simulated Gemini 4 Argon)",
        aspect_ratio=detected_aspect,  # type: ignore[arg-type]
        applied_fixes_summary=fixes_summary,
        scenes=scenes,
        estimated_veo_cost_usd=cost,
    )
