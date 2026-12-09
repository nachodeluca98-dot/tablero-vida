"""Wrappers de ffmpeg / ffprobe."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np


class FFmpegError(RuntimeError):
    pass


def run(cmd: list[str], capture: bool = False) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=not capture or None)
    if proc.returncode != 0:
        err = proc.stderr if isinstance(proc.stderr, str) else proc.stderr.decode(errors="replace")
        raise FFmpegError(f"Falló: {' '.join(cmd[:6])} ...\n{err[-2000:]}")
    return proc


def ffmpeg(*args: str) -> subprocess.CompletedProcess:
    return run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error", *args])


@dataclass
class Info:
    width: int
    height: int
    fps: float
    duration: float
    has_audio: bool

    @property
    def vertical(self) -> bool:
        return self.height > self.width


def probe(path: Path) -> Info:
    out = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)]).stdout
    data = json.loads(out)
    v = next(s for s in data["streams"] if s["codec_type"] == "video")
    w, h = int(v["width"]), int(v["height"])
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    rot = int(v.get("tags", {}).get("rotate", rot))
    if abs(rot) % 180 == 90:  # los celulares guardan vertical como horizontal + rotación
        w, h = h, w
    num, den = (v.get("avg_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den) if float(den) else 30.0
    dur = float(data["format"].get("duration") or v.get("duration") or 0)
    has_audio = any(s["codec_type"] == "audio" for s in data["streams"])
    return Info(w, h, fps, dur, has_audio)


def load_mono(path: Path, sr: int, start: float = 0.0, dur: float | None = None) -> np.ndarray:
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{start}"]
    if dur:
        cmd += ["-t", f"{dur}"]
    cmd += ["-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    raw = run(cmd, capture=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def check_tools() -> dict[str, str | None]:
    found = {t: shutil.which(t) for t in ("ffmpeg", "ffprobe")}
    for mod in ("librosa", "faster_whisper", "yaml", "typer"):
        try:
            __import__(mod)
            found[mod] = "ok"
        except ImportError:
            found[mod] = None
    found["rclone"] = shutil.which("rclone")
    return found
