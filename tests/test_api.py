"""End-to-end API tests for ABCD Creative Studio (Stage 1 -> Stage 2 -> Stage 3 loop)."""

from __future__ import annotations

import time
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_health_and_presets():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    presets = client.get("/api/presets").json()["presets"]
    assert len(presets) >= 2


def test_full_three_stage_closed_loop():
    # Ensure demo mode
    client.post("/api/config", json={"mode": "demo"})

    # 1. Stage 1 — Audit an intentionally weak opening script
    weak_req = {
        "campaign_name": "Aurora Park — SkyRealm 2027",
        "brand_name": "Aurora Park",
        "objective": "Awareness",
        "aspect_ratio": "16:9",
        "target_duration_seconds": 18,
        "script_text": (
            "[00:00-00:06] Slow wide aerial drone shot gliding peacefully over misty trees. No voiceover yet.\n"
            "[00:06-00:12] A family looks up. Narrator (formal): An unprecedented paradigm shift for discerning guests.\n"
            "[00:12-00:18] Coaster launches. Opening Summer 2027."
        ),
        "storyboard_notes": "Wide establishing intro.",
        "veo_model": "veo-3.1-fast-generate-001",
    }
    r1 = client.post("/api/audit-concept", json=weak_req)
    assert r1.status_code == 200, r1.text
    audit1 = r1.json()
    assert audit1["overall_score"] < 70
    assert len(audit1["scenes"]) == 3
    project_id = audit1["project_id"]

    # 2. Stage 2 — Generate all 3 scenes via FFmpeg Demo Renderer & poll jobs
    scenes = audit1["scenes"]
    for sc in scenes:
        g = client.post(
            "/api/generate-scene",
            json={
                "project_id": project_id,
                "scene": sc,
                "aspect_ratio": "16:9",
                "veo_model": "veo-3.1-fast-generate-001",
                "resolution": "720p",
                "brand_name": "Aurora Park",
                "campaign_name": "Aurora Park — SkyRealm 2027",
            },
        )
        assert g.status_code == 200, g.text
        job_id = g.json()["job_id"]

        for _ in range(30):
            js = client.get(f"/api/jobs/{job_id}").json()
            if js["status"] == "ready":
                sc["generated_video_url"] = js["video_url"]
                break
            assert js["status"] != "error", js
            time.sleep(0.25)
        assert sc.get("generated_video_url"), f"Scene {sc['scene_number']} did not finish"

    # Stitch all 3 MP4 clips with FFmpeg
    st = client.post(
        "/api/stitch-animatic",
        json={
            "project_id": project_id,
            "campaign_name": "Aurora Park — SkyRealm 2027",
            "aspect_ratio": "16:9",
            "scenes": scenes,
        },
    )
    assert st.status_code == 200, st.text
    stitched = st.json()
    assert stitched["scene_count"] == 3
    assert stitched["total_duration_seconds"] >= 15.0

    # Verify stitched MP4 is downloadable via /media
    media_resp = client.get(stitched["stitched_video_url"])
    assert media_resp.status_code == 200
    assert len(media_resp.content) > 10_000

    # 3. Stage 3 — Video ABCDs Assessment (Iteration #1 baseline)
    a1 = client.post(
        "/api/assess-video",
        json={
            "project_id": project_id,
            "campaign_name": "Aurora Park — SkyRealm 2027",
            "brand_name": "Aurora Park",
            "objective": "Awareness",
            "aspect_ratio": "16:9",
            "video_url": stitched["stitched_video_url"],
            "scenes": scenes,
            "iteration": 1,
        },
    )
    assert a1.status_code == 200, a1.text
    score1 = a1.json()["overall_score"]
    assert score1 < 75

    # Patch Scene 1 & Scene 3 per recommendations and verify score jumps in Iteration #2
    scenes[0]["veo_prompt"] = (
        "Dynamic rapid-cut close-up burst at Aurora Park branded archway logo in bright high-contrast daylight. "
        "Upbeat voiceover says: Welcome to Aurora Park!"
    )
    scenes[0]["audio_direction"] = "Energetic SFX + upbeat voiceover says: Welcome to Aurora Park!"
    scenes[0]["on_screen_super"] = "AURORA PARK · OPENING 2027"
    scenes[1]["veo_prompt"] = "Close-up of smiling family cheering together in bright Aurora Park colors. Warm conversational voiceover."
    scenes[1]["visual_description"] = "Smiling family cheering together inside Aurora Park."
    scenes[1]["on_screen_super"] = "BUILT FOR BIG ADVENTURES"
    scenes[2]["veo_prompt"] = "Bold finale with Aurora Park logo and spoken CTA: Pre-register now for early access tickets!"
    scenes[2]["on_screen_super"] = "PRE-REGISTER NOW"

    a2 = client.post(
        "/api/assess-video",
        json={
            "project_id": project_id,
            "campaign_name": "Aurora Park — SkyRealm 2027",
            "brand_name": "Aurora Park",
            "objective": "Awareness",
            "aspect_ratio": "16:9",
            "video_url": stitched["stitched_video_url"],
            "scenes": scenes,
            "iteration": 2,
        },
    )
    assert a2.status_code == 200, a2.text
    res2 = a2.json()
    assert res2["overall_score"] > score1 + 20
    assert res2["previous_score"] == score1
    assert res2["verdict"] == "READY_FOR_PRODUCTION"

    # 4. Verify 1-click Plan Remediated Scenes (with custom last-second notes) + Super/CTA burn-in stitch
    plan = client.post(
        "/api/plan-remediated-scenes",
        json={
            "project_id": project_id,
            "campaign_name": "Aurora Park — SkyRealm 2027",
            "brand_name": "Aurora Park",
            "objective": "Awareness",
            "aspect_ratio": "16:9",
            "video_url": stitched["stitched_video_url"],
            "features": a1.json()["features"],
            "custom_instructions": "Keep exact same character in all 3 scenes and remove sky text.",
            "veo_model": "veo-3.1-fast-generate-001",
        },
    )
    assert plan.status_code == 200, plan.text
    pjson = plan.json()
    assert len(pjson["scenes"]) == 3
    assert all(s["on_screen_super"] for s in pjson["scenes"])
    assert any("custom director notes" in x.lower() for x in pjson["applied_fixes_summary"])
    assert "Keep exact same character" in pjson["scenes"][0]["veo_prompt"]

    # Stitch with burn_supers=True
    for idx, sc in enumerate(pjson["scenes"]):
        sc["generated_video_url"] = scenes[idx]["generated_video_url"]
    st2 = client.post(
        "/api/stitch-animatic",
        json={
            "project_id": project_id,
            "campaign_name": "Aurora Park — SkyRealm 2027",
            "aspect_ratio": "16:9",
            "burn_supers": True,
            "scenes": pjson["scenes"],
        },
    )
    assert st2.status_code == 200, st2.text
    assert st2.json()["total_duration_seconds"] >= 15.0

    # 5. Verify independent single-gap Stage 1 fix updates both script and storyboard notes
    first_fail = next(f for f in audit1["features"] if f["status"] == "FAIL")
    fix_resp = client.post(
        "/api/fix-concept-gap",
        json={
            "campaign_name": weak_req["campaign_name"],
            "brand_name": weak_req["brand_name"],
            "objective": weak_req["objective"],
            "aspect_ratio": weak_req["aspect_ratio"],
            "script_text": weak_req["script_text"],
            "storyboard_notes": weak_req["storyboard_notes"],
            "feature": first_fail,
        },
    )
    assert fix_resp.status_code == 200, fix_resp.text
    fjson = fix_resp.json()
    assert fjson["updated_script"] != weak_req["script_text"]
    assert fjson["change_summary"]


def test_docx_import_30s_and_character_reference():
    import io
    import zipfile

    client.post("/api/config", json={"mode": "demo"})

    # Build a minimal valid .docx in memory
    docx_buf = io.BytesIO()
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        "<w:p><w:r><w:t>[00:00-00:06] Fast close-up burst at Aurora Park archway logo with voiceover: Welcome to Aurora Park!</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>[00:06-00:12] Hero mascot character waves to excited families.</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>[00:12-00:18] Rollercoaster plunge in daylight.</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>[00:18-00:24] Kids cheering together in brand colors.</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>[00:24-00:30] Logo lockup and CTA: Book now for early tickets!</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    with zipfile.ZipFile(docx_buf, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
    docx_buf.seek(0)

    ext_resp = client.post(
        "/api/extract-brief",
        files={"file": ("campaign_30s.docx", docx_buf.read(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert ext_resp.status_code == 200, ext_resp.text
    ext_data = ext_resp.json()
    assert "[00:24-00:30]" in ext_data["script_text"]
    pid = ext_data["project_id"]

    # Upload a tiny 1x1 PNG as character reference
    png_1x1 = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
        b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    up_resp = client.post(
        "/api/upload",
        data={"project_id": pid},
        files={"file": ("hero_char.png", png_1x1, "image/png")},
    )
    assert up_resp.status_code == 200, up_resp.text
    char_url = up_resp.json()["url"]

    # Audit 30s concept -> must produce 5 x 6s scenes = 30s
    a30 = client.post(
        "/api/audit-concept",
        json={
            "project_id": pid,
            "campaign_name": "Aurora Park 30s Spot",
            "brand_name": "Aurora Park",
            "objective": "Action",
            "aspect_ratio": "16:9",
            "target_duration_seconds": 30,
            "script_text": ext_data["script_text"],
            "character_reference_image_urls": [char_url],
        },
    )
    assert a30.status_code == 200, a30.text
    a30_data = a30.json()
    assert len(a30_data["scenes"]) == 5
    assert sum(s["duration_seconds"] for s in a30_data["scenes"]) == 30

    # Generate Scene 1 passing character_reference_image_urls
    g = client.post(
        "/api/generate-scene",
        json={
            "project_id": pid,
            "scene": a30_data["scenes"][0],
            "aspect_ratio": "16:9",
            "veo_model": "veo-3.1-fast-generate-001",
            "resolution": "720p",
            "brand_name": "Aurora Park",
            "campaign_name": "Aurora Park 30s Spot",
            "character_reference_image_urls": [char_url],
        },
    )
    assert g.status_code == 200, g.text
    job_id = g.json()["job_id"]
    for _ in range(30):
        js = client.get(f"/api/jobs/{job_id}").json()
        if js["status"] == "ready":
            assert js["video_url"]
            break
        assert js["status"] != "error", js
        time.sleep(0.25)


def test_veo_third_party_ip_error_detection():
    from backend.vertex_service import _is_veo_third_party_ip_error

    assert _is_veo_third_party_ip_error(
        "Veo generation failed: {'code': 3, 'message': 'The prompt could not be submitted due to the interests of third-party content providers. Support codes: 35561575'}"
    )
    assert not _is_veo_third_party_ip_error("Quota exceeded for Veo 3.1")


def test_latest_gemini_model_default_and_endpoint_routing():
    from backend.vertex_service import _gemini_location_for_model

    cfg = client.get("/api/config").json()
    assert cfg["gemini_model"] == "gemini-4-argon"
    assert _gemini_location_for_model("gemini-4-argon", "us-central1") == "global"
    assert _gemini_location_for_model("gemini-3.5-flash", "us-central1") == "global"
    assert _gemini_location_for_model("gemini-2.5-pro", "us-central1") == "us-central1"
