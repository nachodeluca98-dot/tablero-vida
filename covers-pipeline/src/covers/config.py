"""Carga de brief.yaml + preset, y utilidades de tiempo."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "input"
OUTPUT = ROOT / "output"
PRESETS = ROOT / "presets"

FORMATOS = {"vertical": (1080, 1920), "horizontal": (1920, 1080), "cuadrado": (1080, 1080)}
REENCUADRES = {"centro", "fondo-desenfocado"}
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".m4v")


def tc(value) -> float:
    """'01:12' | '1:02:03.5' | 72 -> segundos."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    secs = 0.0
    for part in str(value).strip().split(":"):
        secs = secs * 60 + float(part)
    return secs


def fmt_tc(secs: float) -> str:
    m, s = divmod(max(secs, 0), 60)
    return f"{int(m):02d}:{s:05.2f}"


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


@dataclass
class Cover:
    name: str
    dir: Path
    out: Path
    brief: dict
    estilo: dict

    @property
    def master(self) -> Path:
        for p in sorted(self.dir.iterdir()):
            if p.stem == "master" and p.suffix.lower() in VIDEO_EXT:
                return p
        raise FileNotFoundError(f"No encuentro master.mp4 (o .mov/.mkv) en {self.dir}")

    @property
    def audio_wav(self) -> Path | None:
        p = self.dir / "audio.wav"
        return p if p.exists() else None

    @property
    def tmp(self) -> Path:
        p = self.out / ".tmp"
        p.mkdir(parents=True, exist_ok=True)
        return p


def load_cover(name: str) -> Cover:
    d = INPUT / name
    brief_path = d / "brief.yaml"
    if not brief_path.exists():
        raise FileNotFoundError(f"No existe {brief_path}. Creálo con: covers nuevo {name}")
    brief = yaml.safe_load(brief_path.read_text(encoding="utf-8")) or {}
    preset_name = brief.get("preset", "estilo-base")
    preset_path = PRESETS / f"{preset_name}.yaml"
    if not preset_path.exists():
        raise FileNotFoundError(f"No existe el preset {preset_path}")
    estilo = yaml.safe_load(preset_path.read_text(encoding="utf-8")) or {}
    # El brief puede pisar valores del preset con una clave `estilo:`
    estilo = deep_merge(estilo, brief.get("estilo", {}))
    validate(brief)
    out = OUTPUT / name
    out.mkdir(parents=True, exist_ok=True)
    return Cover(name, d, out, brief, estilo)


def validate(brief: dict) -> None:
    ids = set()
    for c in brief.get("clips", []) or []:
        cid = c.get("id")
        if not cid:
            raise ValueError("Cada clip necesita un `id`")
        if cid in ids:
            raise ValueError(f"id de clip repetido: {cid}")
        ids.add(cid)
        if tc(c.get("hasta")) <= tc(c.get("desde")):
            raise ValueError(f"{cid}: `hasta` tiene que ser mayor que `desde`")
        fmt = c.get("formato", "vertical")
        if fmt not in FORMATOS:
            raise ValueError(f"{cid}: formato '{fmt}' no válido ({', '.join(FORMATOS)})")
        rq = c.get("reencuadre", "centro")
        if rq not in REENCUADRES:
            raise ValueError(f"{cid}: reencuadre '{rq}' no soportado todavía ({', '.join(sorted(REENCUADRES))})")
