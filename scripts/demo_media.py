"""Encode the CDP screencast frames into demo.mp4 + demo.gif with ffmpeg.

Run after `frontend/scripts/demo-gif.mjs`:
    python scripts/demo_media.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRAMES = ROOT / ".tmp" / "demo-frames"
OUT = ROOT / "docs" / "screenshots"
FFMPEG = shutil.which("ffmpeg") or r"F:\ffmpeg\ffmpeg-8.1.1-essentials_build\bin\ffmpeg.exe"


def build_concat() -> Path:
    payload = json.loads((FRAMES / "timestamps.json").read_text(encoding="utf-8"))
    frames = payload["frames"]
    lines: list[str] = []
    for index, frame in enumerate(frames):
        following = frames[index + 1]["t"] if index + 1 < len(frames) else frame["t"] + 500
        duration = max(0.04, (following - frame["t"]) / 1000)
        lines.append(f"file '{frame['file']}'")
        lines.append(f"duration {duration:.3f}")
    lines.append(f"file '{frames[-1]['file']}'")
    concat = FRAMES / "concat.txt"
    concat.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return concat


def run(command: list[str]) -> None:
    print("$", " ".join(command))
    subprocess.run(command, check=True)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    concat = build_concat()
    mp4 = OUT / "demo.mp4"
    gif = OUT / "demo.gif"
    run(
        [
            FFMPEG,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat),
            "-vf",
            "scale=1280:-2,format=yuv420p",
            "-r",
            "12",
            "-c:v",
            "libx264",
            "-crf",
            "24",
            "-preset",
            "veryfast",
            "-movflags",
            "+faststart",
            str(mp4),
        ]
    )
    run(
        [
            FFMPEG,
            "-y",
            "-i",
            str(mp4),
            "-vf",
            (
                "fps=7,scale=900:-1:flags=lanczos,"
                "split[a][b];[a]palettegen=stats_mode=diff[p];"
                "[b][p]paletteuse=dither=bayer:bayer_scale=3"
            ),
            "-loop",
            "0",
            str(gif),
        ]
    )
    for path in (mp4, gif):
        print(f"{path.name}: {path.stat().st_size / 1024 / 1024:.2f} MiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
