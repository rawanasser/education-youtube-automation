#!/usr/bin/env python3
"""Render a draft YouTube Short from a JSON brief with free local tools.

Requires Pillow, ffmpeg, ffprobe and espeak-ng. Never publishes videos.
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

WIDTH, HEIGHT, FPS = 540, 960, 12
BG = (10, 15, 28)
WHITE = (245, 247, 250)
MUTED = (165, 178, 198)
CYAN = (75, 210, 225)
GOLD = (255, 190, 90)
PURPLE = (166, 145, 255)


def run(command: list[str]) -> None:
    subprocess.run(command, check=True)


def font(size: int, bold: bool = False):
    path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    return ImageFont.truetype(path, size) if Path(path).exists() else ImageFont.load_default()


def centered(draw, text: str, y: int, fnt, fill=WHITE) -> None:
    box = draw.textbbox((0, 0), text, font=fnt)
    draw.text(((WIDTH - (box[2] - box[0])) / 2, y), text, font=fnt, fill=fill)


def arrow(draw, start, end, color, width: int = 7) -> None:
    draw.line((start, end), fill=color, width=width)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    length = 20
    left = (end[0] - length * math.cos(angle - 0.5), end[1] - length * math.sin(angle - 0.5))
    right = (end[0] - length * math.cos(angle + 0.5), end[1] - length * math.sin(angle + 0.5))
    draw.polygon((end, left, right), fill=color)


def draw_wheel(draw, t: float, cx=270, cy=470, radius=175, tilt=0.0) -> None:
    squash = max(0.35, abs(math.cos(tilt)))
    rx, ry = radius * squash, radius
    draw.ellipse((cx-rx, cy-ry, cx+rx, cy+ry), outline=WHITE, width=9)
    draw.ellipse((cx-rx+17, cy-ry+17, cx+rx-17, cy+ry-17), outline=(70, 91, 120), width=3)
    for i in range(12):
        a = t * 7 + i * math.tau / 12
        draw.line((cx, cy, cx + math.cos(a) * rx, cy + math.sin(a) * ry), fill=(95, 122, 157), width=3)
    draw.ellipse((cx-13, cy-13, cx+13, cy+13), fill=GOLD)


def frame_for_scene(scene_index: int, local_t: float, caption: str) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(image)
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
        draw.arc((105, 285, 435, 615), start=205, end=520, fill=PURPLE, width=5)
        arrow(draw, (270, 470), (270 + 220 * math.sin(angle), 470 - 220 * math.cos(angle)), CYAN, 9)
        arrow(draw, (270, 470), (155, 440), GOLD, 7)
        centered(draw, "TORQUE CHANGES L", 710, font(24, True), GOLD)
        centered(draw, "The axis changes direction", 755, font(18), MUTED)

    draw.rounded_rectangle((34, 820, 506, 900), radius=18, fill=(23, 33, 52))
    fnt, lines, line = font(20, True), [], ""
    for word in caption.split():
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
    return [s.strip() for s in re.split(r"(?<=[.!?])\\s+", text.strip()) if s.strip()]


def write_srt(narration: str, duration: float, destination: Path) -> None:
    sentences = split_sentences(narration)
    total_words = sum(len(s.split()) for s in sentences) or 1
    cursor, entries = 0.0, []
    for sentence in sentences:
        end = cursor + duration * len(sentence.split()) / total_words
        entries.append((cursor, min(duration, end), sentence))
        cursor = end

    def stamp(seconds: float) -> str:
        ms = int(round(seconds * 1000))
        hours, ms = divmod(ms, 3_600_000)
        minutes, ms = divmod(ms, 60_000)
        secs, ms = divmod(ms, 1000)
        return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"

    with destination.open("w", encoding="utf-8") as handle:
        for i, (start, end, sentence) in enumerate(entries, 1):
            handle.write(f"{i}\\n{stamp(start)} --> {stamp(end)}\\n{sentence}\\n\\n")


def audio_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as audio:
        return audio.getnframes() / float(audio.getframerate())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--brief", default="content/shorts/001_gyroscopic_precession.json")
    parser.add_argument("--output-dir", default="output/short-001")
    args = parser.parse_args()

    brief = json.loads(Path(args.brief).read_text(encoding="utf-8"))
    production = brief.get("production", {})
    if production.get("publish_automatically") is not False or production.get("approval_required") is not True:
        raise SystemExit("Safety check failed: human approval is mandatory and auto-publishing is disabled.")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="short-render-") as temp:
        temp_dir = Path(temp)
        audio_path, srt_path = output_dir / "narration.wav", output_dir / "captions.srt"
        run(["espeak-ng", "-v", "en-us", "-s", "150", "-w", str(audio_path), brief["narration"]])
        duration = audio_duration(audio_path)
        write_srt(brief["narration"], duration, srt_path)

        scenes = brief["scenes"]
        timeline_start = float(scenes[0]["start"])
        timeline_end = float(scenes[-1]["end"])
        timeline_duration = timeline_end - timeline_start
        frame_index = 0
        for scene_index, scene in enumerate(scenes):
            scene_duration = float(scene["end"]) - float(scene["start"])
            rendered_scene_duration = duration * scene_duration / timeline_duration
            count = max(1, round(rendered_scene_duration * FPS))
            for frame_number in range(count):
                image = frame_for_scene(scene_index, frame_number / FPS, scene["caption"])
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
            "-i", str(audio_path), "-vf", f"scale=1080:1920:flags=lanczos,{subtitle_filter}",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
            "-shortest", "-movflags", "+faststart", str(video_path)
        ])

    metadata = {
        "video_id": brief["video_id"], "title": brief["title"],
        "duration_seconds": round(duration, 2), "video_file": video_path.name,
        "captions_file": srt_path.name, "status": "awaiting_human_approval",
        "published": False
    }
    (output_dir / "review.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
