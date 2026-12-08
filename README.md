<div align="center">

<br />

# ABCD Creative Studio

### Pre-Production Storyboard Audit &rarr; Veo 3.1 Animatics &rarr; YouTube ABCDs Detector on Vertex AI

[![Google Cloud](https://img.shields.io/badge/Google_Cloud-Vertex_AI-4285F4?style=for-the-badge&logo=google-cloud&logoColor=white)](https://cloud.google.com/vertex-ai)
[![Gemini](https://img.shields.io/badge/Gemini-4_Argon-1A73E8?style=for-the-badge&logo=google-gemini&logoColor=white)](https://cloud.google.com/vertex-ai/generative-ai/docs/models/gemini)
[![Veo 3.1](https://img.shields.io/badge/Veo_3.1-Video_Generation-34A853?style=for-the-badge&logo=google-cloud&logoColor=white)](https://cloud.google.com/vertex-ai/generative-ai/docs/video/overview)
[![Cloud Run](https://img.shields.io/badge/Deploy-Cloud_Run_+_IAP-FBBC04?style=for-the-badge&logo=google-cloud&logoColor=black)](https://cloud.google.com/run)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI_+_FFmpeg-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![License](https://img.shields.io/badge/License-Apache_2.0-EA4335?style=for-the-badge)](./LICENSE)

<p>
  Validate video ad scripts and storyboards against Google&rsquo;s <strong>YouTube ABCD 2.0</strong> creative effectiveness framework <em>before</em> committing full video production spend &mdash; generating low-cost <strong>Veo 3.1</strong> animatics and running closed-loop multimodal video assessments inside your own Google Cloud project.
</p>

<br />

<img src="./docs/screenshots/01-stage1-studio-home.png" alt="ABCD Creative Studio — Google Cloud Material 3 Workspace" width="100%" />

</div>

---

## Why This Exists

Marketing and creative teams frequently discover that a video ad misses YouTube&rsquo;s **ABCD** best practices (*Attention, Branding, Connection, Direction* &mdash; especially inside the critical **00:00&ndash;00:05 Skip Gate**) only **after** paying for full live-action or CGI production.

**ABCD Creative Studio** turns pre-production into a fast, repeatable, enterprise-safe validation loop:

1. **Catch creative gaps in seconds** before generating a single frame of video.
2. **Generate a 15&ndash;24s storyboard animatic with native audio** on **Veo 3.1 Fast** for **~$1.80** instead of risking tens of thousands on post-shoot re-edits.
3. **Run the multimodal YouTube ABCDs Detector** on the rendered animatic (or any uploaded agency MP4 rough cut), jump straight to flagged timestamps, and **patch & regenerate only the failing 4&ndash;6s scene** (~$0.60) until the creative hits green.

---

## End-to-End Architecture

```mermaid
flowchart LR
    A["Script & Storyboard<br/>(PDF/Word + PNG/JPG Frames)"] --> B["Stage 1: Pre-Production Audit<br/>Vertex AI Gemini 4 Argon (Global)"]
    B --> C["13-Feature ABCD 2.0 Scorecard<br/>+ Shot-by-Shot Veo Plan"]
    C --> D["Stage 2: Scene Generator<br/>Vertex AI Veo 3.1 (4-8s Clips)"]
    D --> E["FFmpeg Multi-Scene Stitcher<br/>24fps H.264/AAC + GCS"]
    E --> F["Stage 3: Video ABCDs Detector<br/>Vertex AI Multimodal Audio + Video"]
    F -->|"Score < 80: 1-Click Scene Patch"| D
    F -->|"Score >= 80: Green-Light"| G["Agency Handoff<br/>Approved Animatic + PDF/JSON Report"]
```

---

## Visual Walkthrough

### Stage 1 &mdash; Script &amp; Storyboard Pre-Production Audit
Import an agency **PDF deck, Word (`.docx`), or `.txt` script** (or select a built-in `16:9` YouTube In-Stream / `9:16` YouTube Shorts starter campaign), choose your target length (`12s`, `18s`, `22s`, or **`30s` 5&times;6s**), and optionally attach storyboard frames plus up to **3 Character / Brand Reference Images**. Gemini evaluates all **13 official ABCDs Detector Core Features**, highlights **First 5s Critical** gaps, provides independent per-gap **Fix this gap** buttons alongside **Apply AI fixes &amp; re-audit**, and breaks the brief into Veo 3.1 scene prompts.

<p align="center">
  <img src="./docs/screenshots/02-stage1-preaudit-scorecard.png" alt="Stage 1 Pre-Production ABCD Audit Scorecard" width="100%" />
</p>

### Stage 2 &mdash; Scene-by-Scene Veo 3.1 Animatic Studio &amp; FFmpeg Stitcher
Edit any scene&rsquo;s Veo 3.1 visual prompt, audio/voiceover cue, on-screen super, or duration (`4s / 6s / 8s`), lock in up to **3 Character / Brand Reference Images** via Veo 3.1 Reference-to-Video (`ASSET`) for cross-scene character continuity, choose your Veo 3.1 tier (`Fast`, `Lite`, or `Standard`) with a live cost meter, generate clips with native audio, and stitch them with broadcast-safe Super/CTA overlays via FFmpeg.

<p align="center">
  <img src="./docs/screenshots/03-stage2-veo-animatic-studio.png" alt="Stage 2 Veo 3.1 Animatic Studio and Stitched Theater" width="100%" />
</p>

### Stage 3 &mdash; Multimodal YouTube ABCDs Detector &amp; Closed-Loop Re-Prompt
Evaluate the stitched animatic &mdash; or upload any existing MP4 rough cut directly &mdash; with clickable timestamp jump-links (`▶ 00:00–00:05`), iteration-over-iteration score deltas (`Iter #1 → Iter #2`), JSON/PDF export, independent **Fix Scene &amp; regenerate** buttons per gap, and a 1-click **Apply all fixes &amp; regenerate video** pipeline.

<p align="center">
  <img src="./docs/screenshots/04-stage3-video-abcds-scorecard.png" alt="Stage 3 Video ABCDs Detector Scorecard" width="100%" />
</p>

---

## Official YouTube ABCD 2.0 Rubric Implemented

Aligned with [`google-marketing-solutions/abcds-detector`](https://github.com/google-marketing-solutions/abcds-detector) (13 Core Universal Features + YouTube Shorts `9:16` extensions):

| Pillar | Feature ID | Criterion | First 5s Critical |
| :--- | :--- | :--- | :---: |
| **Attention** | `a_heartbeat_story_arc` | Heartbeat Story Arc &amp; Quick Pacing | Yes |
| **Attention** | `a_tightly_framed_overall` | Tight Framing &amp; Mobile Visual Clarity | &mdash; |
| **Attention** | `a_has_audio` | Intentional Audio Design (VO, SFX, Music) | Yes |
| **Attention** | `a_has_supers` | On-Screen Supers (Text Overlays) | &mdash; |
| **Attention** | `a_supers_w_audio` | Supers Synchronized with Spoken Audio | &mdash; |
| **Branding** | `b_brand_visualized` | Brand Visualized Overall | &mdash; |
| **Branding** | `b_brand_visualized_in_first_5_sec` | Brand Visualized in First 5 Seconds | Yes |
| **Branding** | `b_brand_mention` | Spoken Audio Brand Mention | &mdash; |
| **Branding** | `b_brand_mention_speech_see_and_say_first_5s` | See &amp; Say Brand Mention (First 5s) | Yes |
| **Branding** | `b_brand_palette_multiple_brand_elements` | Multiple Brand Elements &amp; Palette | &mdash; |
| **Connection** | `c_people_overall` | Human Presence &amp; Relatable Characters | &mdash; |
| **Connection** | `c_casual_language` | Focused, Conversational Language | &mdash; |
| **Direction** | `d_visual_cta` | Clear Visual &amp; Spoken Call to Action (CTA) | &mdash; |
| **Shorts (`9:16`)** | `s_vertical_safe_zone` | 9:16 Vertical Framing &amp; UI Safe Zones | Yes |
| **Shorts (`9:16`)** | `s_immediate_2s_hook` | Immediate 0&ndash;2s Scroll-Stop Hook | Yes |

---

## Built for Enterprise Creative Teams (Vertex AI vs. AI Studio)

| Capability | Vertex AI (`aiplatform.googleapis.com`) | Developer Prototyping Tools |
| :--- | :--- | :--- |
| **Unreleased Campaign IP Protection** | Google Cloud Enterprise ToS &mdash; **zero model training** on scripts, storyboards, or videos | Consumer/free tiers may retain inputs for product improvement |
| **Governance &amp; Security** | Cloud IAM, IAP SSO, VPC-SC, CMEK, Data Residency, **C2PA Content Credentials** | API-key management only |
| **Veo 3.1 Cost Tiers (720p w/ audio)** | **Lite** `$0.05/s` &middot; **Fast** `$0.10/s` &middot; **Standard** `$0.40/s` | Limited enterprise quota controls |
| **Built-in Demo Mode** | Toggle between **Live Vertex AI** and **Demo Mode** (local FFmpeg animatics at `$0`) anytime | &mdash; |

---

## Quickstart

### Prerequisites
* **Python 3.11+** and **FFmpeg** (`brew install ffmpeg` or `sudo apt install ffmpeg`)
* *(Optional for Live Vertex AI mode)* A Google Cloud project with **Vertex AI API** (`aiplatform.googleapis.com`) enabled and Application Default Credentials (`gcloud auth application-default login`)

### 1. Run Locally (Demo Mode or Live Vertex AI)

```bash
git clone https://github.com/merdogdu2/Merlin-ABCD-Creative-Studio.git
cd Merlin-ABCD-Creative-Studio

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Optional: configure Live Vertex AI via .env (or configure directly in the UI Settings drawer)
cp .env.example .env

uvicorn backend.main:app --host 0.0.0.0 --port 8080 --reload
```

Open **http://localhost:8080** in your browser:
* Starts cleanly in **Demo Mode** (renders real H.264/AAC storyboard animatics via Pillow + FFmpeg and runs reactive ABCD scoring at `$0` spend).
* Click the **Settings** icon in the top-right bar to enter your `GCP Project ID`, `Region` (`us-central1`), and optional `GCS Bucket`, then toggle **Vertex AI** to run live **Gemini 4 Argon** (`global` endpoint) + **Veo 3.1** (`us-central1`).

### 2. Deploy to Google Cloud Run (with Enterprise IAP SSO)

```bash
chmod +x deploy.sh
./deploy.sh YOUR_GCP_PROJECT_ID us-central1 YOUR_OPTIONAL_GCS_BUCKET
```

Then enable **Cloud Run built-in IAP** so colleagues sign in directly with Google SSO (zero public exposure):

```bash
gcloud beta run services update abcd-creative-studio \
  --project=YOUR_GCP_PROJECT_ID \
  --region=us-central1 \
  --iap

gcloud beta iap web add-iam-policy-binding \
  --project=YOUR_GCP_PROJECT_ID \
  --resource-type=cloud-run \
  --region=us-central1 \
  --service=abcd-creative-studio \
  --member="user:colleague@yourdomain.com" \
  --role="roles/iap.httpsResourceAccessor"
```

---

## Testing

Run the end-to-end API &amp; FFmpeg stitching test suite:

```bash
pytest -v
```

`tests/test_api.py` validates the entire closed loop: Stage 1 pre-audit &rarr; Stage 2 multi-scene FFmpeg rendering &amp; concatenation &rarr; `/media/` streaming &rarr; Stage 3 baseline assessment &rarr; patched scene Iteration #2 score jump to `READY_FOR_PRODUCTION`.

---

## Project Structure

```text
.
├── backend/
│   ├── main.py              # FastAPI REST API, async job queue, static SPA & media server
│   ├── config.py            # Runtime settings & Veo 3.1 per-second cost estimator
│   ├── abcd_rubric.py       # Official 13 Core Universal + Shorts ABCD 2.0 rubric & weighting
│   ├── vertex_service.py    # Live Vertex AI integration (google-genai Gemini + Veo 3.1 + GCS)
│   ├── video_stitcher.py    # FFmpeg multi-scene normalization/concat + Demo animatic renderer
│   ├── demo_service.py      # Reactive text-aware Demo Mode evaluator & sample presets
│   ├── schemas.py           # Pydantic v2 request/response contracts
│   └── storage.py           # Local snapshot persistence & optional GCS uploader
├── frontend/
│   ├── index.html           # Google Cloud Material 3 Expressive SPA shell (inline Material SVGs)
│   ├── styles.css           # M3 tonal palette, 4-color ABCD tokens, responsive layout
│   └── app.js               # 3-stage state machine, animated SVG rings, closed-loop patching
├── docs/screenshots/        # Live Retina screenshots embedded in this README
├── tests/test_api.py        # End-to-end automated verification suite
├── Dockerfile               # Single-stage Python 3.13 + FFmpeg container for Cloud Run
└── deploy.sh                # One-command Cloud Run deployment script
```

---

## License

Licensed under the [Apache License 2.0](./LICENSE).
