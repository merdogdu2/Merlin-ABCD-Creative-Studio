"""FFmpeg video stitching and Demo Mode animatic renderer."""

from __future__ import annotations

import math
import subprocess
import textwrap
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from backend.config import MEDIA_DIR
from backend.schemas import ScenePlan


# Curated editorial color palettes per scene beat (no cliché purple-on-dark)
SCENE_PALETTES = [
    ((18, 42, 76), (37, 99, 173), (242, 184, 75)),     # Deep Coastal Sapphire + Sunlit Amber
    ((22, 68, 62), (45, 134, 118), (245, 208, 122)),   # Emerald Canopy + Warm Gold
    ((74, 41, 28), (168, 86, 46), (250, 214, 165)),    # Terracotta Sunset + Cream
    ((28, 37, 54), (58, 82, 122), (110, 207, 178)),    # Evening Slate + Mint Highlight
]


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                pass
    return ImageFont.load_default()


def _resolve_dimensions(aspect_ratio: str) -> tuple[int, int]:
    return (720, 1280) if aspect_ratio == "9:16" else (1280, 720)


def _create_storyboard_frame_image(
    scene: ScenePlan,
    aspect_ratio: str,
    brand_name: str,
    campaign_name: str,
    output_png: Path,
    reference_image_path: Optional[Path] = None,
) -> Path:
    """Render a crisp high-res storyboard card (or composite over uploaded storyboard image)."""
    w, h = _resolve_dimensions(aspect_ratio)
    c1, c2, accent = SCENE_PALETTES[(scene.scene_number - 1) % len(SCENE_PALETTES)]

    if reference_image_path and reference_image_path.exists():
        img = Image.open(reference_image_path).convert("RGB")
        # Cover-fit crop to target aspect ratio
        src_ratio = img.width / img.height
        dst_ratio = w / h
        if src_ratio > dst_ratio:
            new_w = int(img.height * dst_ratio)
            left = (img.width - new_w) // 2
            img = img.crop((left, 0, left + new_w, img.height))
        else:
            new_h = int(img.width / dst_ratio)
            top = (img.height - new_h) // 2
            img = img.crop((0, top, img.width, top + new_h))
        img = img.resize((w, h), Image.Resampling.LANCZOS)
        # Subtle dark scrim at top/bottom for legibility
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        for y in range(int(h * 0.25)):
            alpha = int(150 * (1 - y / (h * 0.25)))
            odraw.line([(0, y), (w, y)], fill=(12, 16, 24, alpha))
        for y in range(int(h * 0.62), h):
            alpha = int(195 * ((y - h * 0.62) / (h * 0.38)))
            odraw.line([(0, y), (w, y)], fill=(12, 16, 24, alpha))
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    else:
        img = Image.new("RGB", (w, h), c1)
        draw = ImageDraw.Draw(img)
        # Smooth vertical atmospheric gradient
        for y in range(h):
            t = y / max(1, h - 1)
            r = int(c1[0] * (1 - t) + c2[0] * t)
            g = int(c1[1] * (1 - t) + c2[1] * t)
            b = int(c1[2] * (1 - t) + c2[2] * t)
            draw.line([(0, y), (w, y)], fill=(r, g, b))

        # Subtle architectural horizon & geometric depth shapes (no grid pattern)
        horizon_y = int(h * 0.62)
        draw.ellipse(
            [int(w * 0.58), int(h * 0.14), int(w * 0.92), int(h * 0.14 + w * 0.34)],
            fill=(min(255, c2[0] + 24), min(255, c2[1] + 24), min(255, c2[2] + 20)),
        )
        draw.polygon(
            [(0, horizon_y), (int(w * 0.38), int(h * 0.44)), (int(w * 0.72), horizon_y), (w, int(h * 0.50)), (w, h), (0, h)],
            fill=(max(0, c1[0] - 6), max(0, c1[1] - 6), max(0, c1[2] - 6)),
        )

    draw = ImageDraw.Draw(img)
    pad = int(w * 0.06)

    font_tag = _load_font(max(18, int(w * 0.017)), bold=True)
    font_title = _load_font(max(28, int(w * 0.032)), bold=True)
    font_body = _load_font(max(20, int(w * 0.019)), bold=False)
    font_super = _load_font(max(30, int(w * 0.036)), bold=True)

    # Top bar metadata (Scene number + timecode + brand lockup if brand present in prompt)
    scene_label = f"SCENE {scene.scene_number:02d}  •  {scene.time_range}  •  DEMO ANIMATIC"
    draw.text((pad, pad), scene_label, fill=(235, 240, 248), font=font_tag)

    prompt_lower = (scene.veo_prompt + " " + scene.visual_description + " " + scene.on_screen_super).lower()
    brand_visible = bool(brand_name and (brand_name.lower() in prompt_lower or "logo" in prompt_lower or "brand" in prompt_lower))
    if brand_visible and brand_name:
        badge_text = brand_name.upper()
        bbox = draw.textbbox((0, 0), badge_text, font=font_tag)
        bw = (bbox[2] - bbox[0]) + 28
        bh = (bbox[3] - bbox[1]) + 16
        bx = w - pad - bw
        by = pad - 4
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=6, fill=accent)
        draw.text((bx + 14, by + 7), badge_text, fill=(18, 22, 28), font=font_tag)

    # Center / lower visual storyboard copy
    title_y = int(h * 0.34) if aspect_ratio == "16:9" else int(h * 0.30)
    draw.text((pad, title_y), scene.title, fill=(255, 255, 255), font=font_title)

    wrap_chars = 56 if aspect_ratio == "16:9" else 34
    wrapped_desc = textwrap.wrap(scene.visual_description, width=wrap_chars)[:4]
    y_cursor = title_y + int(w * 0.048)
    for line in wrapped_desc:
        draw.text((pad, y_cursor), line, fill=(224, 232, 242), font=font_body)
        y_cursor += int(w * 0.029)

    # On-screen Super callout bar if defined
    if scene.on_screen_super.strip():
        super_text = scene.on_screen_super.strip()
        super_lines = textwrap.wrap(super_text, width=32 if aspect_ratio == "16:9" else 22)[:2]
        super_y = int(h * 0.72) if aspect_ratio == "16:9" else int(h * 0.66)
        box_h = len(super_lines) * int(w * 0.048) + 28
        draw.rounded_rectangle(
            [pad, super_y - 12, w - pad, super_y - 12 + box_h],
            radius=10,
            fill=(16, 20, 28),
            outline=accent,
            width=2,
        )
        sy = super_y + 2
        for sline in super_lines:
            draw.text((pad + 22, sy), sline, fill=(255, 255, 255), font=font_super)
            sy += int(w * 0.048)

    # Bottom audio cue strip
    audio_y = int(h * 0.90)
    audio_summary = textwrap.shorten(f"AUDIO: {scene.audio_direction}", width=76 if aspect_ratio == "16:9" else 44, placeholder="...")
    draw.text((pad, audio_y), audio_summary, fill=(195, 208, 224), font=font_tag)

    img.save(output_png, format="PNG")
    return output_png


def render_demo_scene_mp4(
    project_id: str,
    scene: ScenePlan,
    aspect_ratio: str,
    brand_name: str,
    campaign_name: str,
    reference_image_path: Optional[Path] = None,
) -> Path:
    """Render a real playable H.264/AAC MP4 animatic clip with subtle motion + audio via FFmpeg."""
    proj_media = MEDIA_DIR / project_id
    proj_media.mkdir(parents=True, exist_ok=True)

    png_path = proj_media / f"scene_{scene.scene_number:02d}_frame.png"
    mp4_path = proj_media / f"scene_{scene.scene_number:02d}.mp4"

    _create_storyboard_frame_image(
        scene=scene,
        aspect_ratio=aspect_ratio,
        brand_name=brand_name,
        campaign_name=campaign_name,
        output_png=png_path,
        reference_image_path=reference_image_path,
    )

    w, h = _resolve_dimensions(aspect_ratio)
    dur = max(4, min(8, int(scene.duration_seconds)))
    fps = 24
    total_frames = dur * fps

    # Distinct pleasant tonal chord frequency per scene so stitched animatic has audible rhythm
    base_freqs = [261.63, 293.66, 329.63, 392.00]
    freq = base_freqs[(scene.scene_number - 1) % len(base_freqs)]

    # Gentle Ken Burns zoom-in with fade in/out
    vf = (
        f"scale={w}:{h},"
        f"zoompan=z='min(zoom+0.0008,1.08)':d={total_frames}:"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={fps},"
        f"fade=t=in:st=0:d=0.35,fade=t=out:st={max(0.5, dur - 0.35):.2f}:d=0.35,"
        f"format=yuv420p"
    )
    af = (
        f"volume=0.08,"
        f"afade=t=in:st=0:d=0.3,afade=t=out:st={max(0.5, dur - 0.3):.2f}:d=0.3"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-loop", "1",
        "-i", str(png_path),
        "-f", "lavfi",
        "-i", f"sine=frequency={freq}:sample_rate=48000:duration={dur}",
        "-t", str(dur),
        "-vf", vf,
        "-af", af,
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-ar", "48000",
        "-ac", "2",
        "-shortest",
        "-movflags", "+faststart",
        str(mp4_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return mp4_path


def stitch_scene_clips(
    project_id: str,
    clip_paths: list[Path],
    aspect_ratio: str,
) -> tuple[Path, float]:
    """Normalize and concatenate multiple scene MP4 clips into one seamless animatic MP4."""
    if not clip_paths:
        raise ValueError("No generated scene clips provided for stitching.")

    proj_media = MEDIA_DIR / project_id
    proj_media.mkdir(parents=True, exist_ok=True)
    out_path = proj_media / "stitched_animatic.mp4"

    w, h = _resolve_dimensions(aspect_ratio)

    # Probe each clip for audio stream; build filter_complex so clips with or without audio concat cleanly
    inputs: list[str] = []
    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    total_duration = 0.0

    for idx, clip in enumerate(clip_paths):
        inputs.extend(["-i", str(clip)])
        dur = probe_video_duration(clip)
        total_duration += dur
        has_audio = probe_has_audio(clip)

        filter_parts.append(
            f"[{idx}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24,format=yuv420p[v{idx}]"
        )
        if has_audio:
            filter_parts.append(
                f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo[a{idx}]"
            )
        else:
            filter_parts.append(
                f"anullsrc=channel_layout=stereo:sample_rate=48000,atrim=duration={dur:.3f}[a{idx}]"
            )
        concat_inputs.append(f"[v{idx}][a{idx}]")

    n = len(clip_paths)
    filter_complex = ";".join(filter_parts) + f";{''.join(concat_inputs)}concat=n={n}:v=1:a=1[vout][aout]"

    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex", filter_complex,
        "-map", "[vout]",
        "-map", "[aout]",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-ar", "48000",
        "-ac", "2",
        "-movflags", "+faststart",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return out_path, round(total_duration, 1)


def probe_video_duration(video_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        val = float(res.stdout.strip())
        return val if math.isfinite(val) and val > 0 else 6.0
    except ValueError:
        return 6.0


def probe_has_audio(video_path: Path) -> bool:
    cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "a",
        "-show_entries", "stream=codec_type",
        "-of", "csv=p=0",
        str(video_path),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return bool(res.stdout.strip())
