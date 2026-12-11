#!/usr/bin/env python3
"""Render an approved-draft YouTube Short from a JSON brief using free local tools.

Requires: Pillow, ffmpeg, ffprobe, espeak-ng.
This renderer creates original procedural visuals; it does not publish to YouTube.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import tempfile
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 540, 960
FPS = 12
BG = (10, 15, 28)
WHITE = (245, 247, 250)
MUTED = (165, 178, 198)
CYAN = (75, 210, 225)
GOLD = (255, 190, 90)
PURPLE = (166, 145, 255)


def run(command: list[str]) -> None:
    subprocess.run(command, check=True)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def centered(draw: ImageDraw.ImageDraw, text: str, y: int, fnt, fill=WHITE) -> None:
    box = draw.textbbox((0, 0), text, font=fnt)
    draw.text(((WIDTH - (box[2] - box[0])) / 2, y), text, font=fnt, fill=fill)


def arrow(draw: ImageDraw.ImageDraw, start: tuple[float, float],
          end: tuple[float, float], color, width: int = 7) -> None:
    draw.line((start, end), fill=color, width=width)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    length = 20
    left = (end[0] - length * math.cos(angle - 0.5),
            end[1] - length * math.sin(angle - 0.5))
    right = (end[0] - length * math.cos(angle + 0.5),
             end[1] - length * math.sin(angle + 0.5))
    draw.polygon((end, left, right), fill=color)


def draw_wheel(draw: ImageDraw.ImageDraw, t: float, cx=270, cy=470,
               radius=175, tilt=0.0) -> None:
    # A deliberately simplified front-view wheel illustration.
    squash = max(0.35, abs(math.cos(tilt)))
    rx, ry = radius * squash, radius
    draw.ellipse((cx-rx, cy-ry, cx+rx, cy+ry), outline=WHITE, width=9)
    draw.ellipse((cx-rx+17, cy-ry+17, cx+rx-17, cy+ry-17),
                 outline=(70, 91, 120), width=3)
    for i in range(12):
        a = t * 7 + i * math.tau / 12
        x = cx + math.cos(a) * rx
        y = cy + math.sin(a) * ry
        draw.line((cx, cy, x, y), fill=(95, 122, 157), width=3)
    draw.ellipse((cx-13, cy-13, cx+13, cy+13), fill=GOLD)


def frame_for_scene(scene_index: int, local_t: float, caption: str) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(image)

    # Subtle vertical guide lines give the animation a consistent visual identity.
    for x in range(35, WIDTH, 70):
        draw.line((x, 100, x, 850), fill=(22, 31, 49), width=1)

    centered(draw, "PHYSICS, VISUALLY", 55, font(20, True), MUTED)

    if scene_index in (0, 1, 4):
        pulse = 1.0 + 0.025 * math.sin(local_t * 5)
        draw_wheel(draw, local_t, radius=int(165 * pulse),
                   tilt=(0.25 * math.sin(local_t * 1.5) if scene_index == 1 else 0.0))
        if scene_index == 1:
            arrow(draw, (100, 470), (165, 400), GOLD, 6)
            arrow(draw, (440, 470), (375, 535), CYAN, 6)
            centered(draw, "APPLIED TORQUE", 690, font(23, True), GOLD)
        elif scene_index == 0:
            centered(draw, "ROTATION", 690, font(25, True), CYAN)
        else:
            centered(draw, "ROTATIONAL MOTION", 690, font(23, True), CYAN)

    elif scene_index == 2:
        draw_wheel(draw, local_t, radius=150)
        arrow(draw, (270, 470), (270, 190), CYAN, 10)
        centered(draw, "ANGULAR MOMENTUM", 710, font(24, True), CYAN)
        centered(draw, "Direction follows the spin axis", 755, font(17), MUTED)

    elif scene_index == 3:
        angle = 0.35 + 0.55 * (0.5 - 0.5 * math.cos(math.pi * min(1, local_t / 10)))
        draw_wheel(draw, local_t, radius=145, tilt=angle)
        # Show the changing axis direction and a circular precession path.
        draw.arc((105, 285, 435, 615), start=205, end=520, fill=PURPLE, width=5)
        arrow(draw, (270, 470), (270 + 220 * math.sin(angle),
                                  470 - 220 * math.cos(angle)), CYAN, 9)
        arrow(draw, (270, 470), (270 - 115, 470 - 30), GOLD, 7)
        centered(draw, "TORQUE CHANGES L", 710, font(24, True), GOLD)
        centered(draw, "The axis changes direction", 755, font(18), MUTED)

    # Caption panel for the current scene.
    draw.rounded_rectangle((34, 820, 506, 900), radius=18, fill=(23, 33, 52))
    fnt = font(20, True)
    words = caption.split()
    lines, line = [], ""
    for word in words:
        candidate = (line + " " + word).strip()
        if draw.textbbox((0, 0), candidate, font=fnt)[2] > 430 and line:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    for i, line in enumerate(lines[:2]):
        centered(draw, line, 837 + i * 27, fnt, WHITE)

    return image


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [part.strip() for part in parts if part.strip()]


def write_srt(narration: str, duration: float, destination: Path) -> None:
    sentences = split_sentences(narration)
    total_words = sum(len(s.split()) for s in sentences) or 1
    cursor = 0.0
    entries = []
    for sentence in sentences:
        span = duration * len(sentence.split()) / total_words
        start, end = cursor, min(duration, cursor + span)
        entries.append((start, end, sentence))
        cursor = end

    def stamp(seconds: float) -> str:
        ms = int(round(seconds * 1000))
        hours, ms = divmod(ms, 3_600_000)
        minutes, ms = divmod(ms, 60_000)
        secs, ms = divmod(ms, 1000)
        return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"

    with destination.open("w", encoding="utf-8") as handle:
        for i, (start, end, sentence) in enumerate(entries, 1):
            handle.write(f"{i}\n{stamp(start)} --> {stamp(end)}\n{sentence}\n\n")


def audio_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as audio:
        return audio.getnframes() / float(audio.getframerate())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--brief", default="content/shorts/001_gyroscopic_precession.json")
    parser.add_argument("--output-dir", default="output/short-001")
    args = parser.parse_args()

    brief_path = Path(args.brief)
    brief = json.loads(brief_path.read_text(encoding="utf-8"))
    if brief.get("production", {}).get("publish_automatically") is not False:
        raise SystemExit("Safety check failed: this pipeline must never auto-publish.")
    if brief.get("production", {}).get("approval_required") is not True:
        raise SystemExit("Safety check failed: human approval must remain required.")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    narration = brief["narration"]

    with tempfile.TemporaryDirectory(prefix="short-render-") as temp:
        temp_dir = Path(temp)
        audio_path = output_dir / "narration.wav"
        srt_path = output_dir / "captions.srt"

        run(["espeak-ng", "-v", "en-us", "-s", "150", "-w",
             str(audio_path), narration])
        duration = audio_duration(audio_path)
        write_srt(narration, duration, srt_path)

        scenes = brief["scenes"]
        frame_index = 0
        for scene_index, scene in enumerate(scenes):
            scene_duration = float(scene["end"]) - float(scene["start"])
            count = max(1, round(scene_duration * FPS))
            for frame_number in range(count):
                local_t = frame_number / FPS
                image = frame_for_scene(scene_index, local_t, scene["caption"])
                image.save(temp_dir / f"frame_{frame_index:05d}.png", optimize=True)
                frame_index += 1

        video_path = output_dir / "review.mp4"
        subtitle_filter = (
            f"subtitles={srt_path.as_posix()}:"
            "force_style='FontName=DejaVu Sans,FontSize=18,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,"
            "BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=135'"
        )
        run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-framerate", str(FPS), "-i", str(temp_dir / "frame_%05d.png"),
            "-i", str(audio_path),
            "-vf", f"scale=1080:1920:flags=lanczos,{subtitle_filter}",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
            "-shortest", "-movflags", "+faststart", str(video_path)
        ])

    metadata = {
        "video_id": brief["video_id"],
        "title": brief["title"],
        "duration_seconds": round(duration, 2),
        "video_file": video_path.name,
        "captions_file": srt_path.name,
        "status": "awaiting_human_approval",
        "published": False
    }
    (output_dir / "review.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
