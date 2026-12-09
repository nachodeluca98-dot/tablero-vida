"""Reencuadre, texto, render final y previews."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import audio
from .config import FORMATOS, Cover, tc
from .media import ffmpeg, probe


@dataclass
class Job:
    id: str
    start: float
    end: float
    formato: str
    reencuadre: str
    textos: list[dict] = field(default_factory=list)  # [{en: seg relativos, texto, dur}]
    ideas: list[str] = field(default_factory=list)

    @property
    def dur(self) -> float:
        return self.end - self.start


def jobs_for(cover: Cover, only: str | None = None) -> list[Job]:
    b = cover.brief
    info = probe(cover.master)
    textos_globales = (b.get("subtitulos") or {}).get("textos_propios") or []
    jobs: list[Job] = []
    for c in b.get("clips") or []:
        s, e = tc(c["desde"]), min(tc(c["hasta"]), info.duration)
        txt = [dict(t, en=tc(t["en"]) - s) for t in textos_globales if s <= tc(t["en"]) < e]
        txt += [dict(t, en=tc(t["en"])) for t in c.get("textos") or []]  # relativos al clip
        jobs.append(Job(c["id"], s, e, c.get("formato", "vertical"), c.get("reencuadre", "centro"),
                        txt, c.get("ideas") or []))
    largo = b.get("video_largo") or {}
    if largo.get("generar", True):
        s, e = tc(largo.get("desde", 0)), tc(largo.get("hasta")) or info.duration
        txt = [dict(t, en=tc(t["en"]) - s) for t in textos_globales if s <= tc(t["en"]) < e]
        jobs.append(Job("youtube-largo", s, e, "horizontal",
                        largo.get("reencuadre", "fondo-desenfocado"), txt))
    if only:
        jobs = [j for j in jobs if j.id == only]
        if not jobs:
            raise ValueError(f"No hay ningún clip con id '{only}'")
    return jobs


def _esc(path: Path) -> str:
    """Escapa una ruta para usarla dentro de un filtergraph."""
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def reframe_filter(W: int, H: int, modo: str, src_w: int, src_h: int, estilo: dict) -> str:
    """Devuelve un filtergraph que toma [0:v] y deja [base] en WxH."""
    same_aspect = abs(src_w / src_h - W / H) < 0.01
    if modo == "centro" or same_aspect:
        return f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1[base]"
    r = estilo["reencuadre"]
    blur = int(r.get("blur", 40))
    small_w, small_h = W // 4 // 2 * 2, H // 4 // 2 * 2  # desenfocar en chico es mucho más rápido
    return (
        f"[0:v]split=2[bgsrc][fgsrc];"
        f"[bgsrc]scale={small_w}:{small_h}:force_original_aspect_ratio=increase,crop={small_w}:{small_h},"
        f"boxblur={max(blur // 4, 1)}:2,eq=brightness={r.get('brillo_fondo', 0)},scale={W}:{H}[bg];"
        f"[fgsrc]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[base]"
    )


def text_filters(job: Job, W: int, H: int, estilo: dict, tmp: Path) -> list[str]:
    t = estilo["texto"]
    escala = W / 1080 if W < H else H / 1080  # el tamaño del preset es sobre 1080 del lado corto
    size = int(t["tamano"] * escala)
    font = t.get("fuente", "Sans")
    font_opt = f"fontfile='{_esc(Path(font))}'" if Path(font).suffix in (".ttf", ".otf") else f"font='{font}'"
    vertical = H > W
    # Safe zones en vertical: nada en el 15% inferior ni en el borde derecho (botones de las apps).
    if vertical:
        x = f"{int(W * 0.05)}+({int(W * 0.80)}-text_w)/2"
        y_frac = min(float(t.get("posicion_y", 0.12)), 0.85 - 0.08)
    else:
        x = "(w-text_w)/2"
        y_frac = float(t.get("posicion_y", 0.12))
    out = []
    for i, item in enumerate(job.textos):
        start = max(float(item["en"]), 0)
        dur = float(item.get("dur", t.get("duracion", 3)))
        f = tmp / f"{job.id}-texto-{i}.txt"
        f.write_text(str(item["texto"]), encoding="utf-8")
        out.append(
            f"drawtext={font_opt}:textfile='{_esc(f)}':fontsize={size}:fontcolor={t['color']}"
            f":borderw={t.get('borde', 0)}:bordercolor={t.get('color_borde', 'black')}"
            f":x={x}:y={int(H * y_frac)}:enable='between(t,{start:.3f},{start + dur:.3f})'"
        )
    return out


def render(cover: Cover, job: Job, offset: float, preview: bool = False, log=print) -> Path:
    estilo = cover.estilo
    W, H = FORMATOS[job.formato]
    info = probe(cover.master)
    if preview:
        escala = estilo["preview"]["alto"] / H
        W, H = int(W * escala) // 2 * 2, int(H * escala) // 2 * 2
    tmp = cover.tmp
    # 1) Audio: segmento (WAV de Reaper sincronizado o audio del master) + loudnorm dos pasadas
    raw = audio.extract_segment(cover, job.start, job.dur, tmp / f"{job.id}-raw.wav", offset)
    norm = tmp / f"{job.id}-norm.wav"
    audio.loudnorm(raw, norm, estilo)
    # 2) Video
    graph = reframe_filter(W, H, job.reencuadre, info.width, info.height, estilo)
    chain = [f"fps={estilo['video']['fps']}"] + text_filters(job, W, H, estilo, tmp) + ["format=yuv420p"]
    graph += f";[base]{','.join(chain)}[v]"
    script = tmp / f"{job.id}{'-preview' if preview else ''}.filter"
    script.write_text(graph, encoding="utf-8")
    if preview:
        dest = cover.out / "previews" / f"{job.id}.mp4"
        venc = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "30"]
        aenc = ["-c:a", "aac", "-b:a", "128k"]
    else:
        dest = cover.out / f"{job.id}.mp4"
        v = estilo["video"]
        venc = ["-c:v", "libx264", "-preset", v["x264_preset"], "-crf", str(v["crf"]),
                "-profile:v", "high", "-movflags", "+faststart"]
        aenc = ["-c:a", "aac", "-b:a", estilo["audio"]["bitrate"]]
    dest.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg("-ss", f"{job.start:.4f}", "-t", f"{job.dur:.4f}", "-i", str(cover.master), "-i", str(norm),
           "-filter_complex_script", str(script), "-map", "[v]", "-map", "1:a",
           *venc, *aenc, "-t", f"{job.dur:.4f}", str(dest))
    return dest


def keyframes(video: Path, dest: Path, n: int = 6, base: float = 0.0) -> Path:
    """Hoja de contacto con n frames (en el medio de cada tramo), rotulados con el tiempo del master."""
    from .config import fmt_tc

    info = probe(video)
    cols = 3 if n > 3 else n
    rows = -(-n // cols)
    th = 480 if info.vertical else 270
    frames_dir = dest.parent / f".{dest.stem}-frames"
    frames_dir.mkdir(exist_ok=True)
    for k in range(n):
        t = (k + 0.5) * info.duration / n
        label = fmt_tc(base + t).replace(":", "\\:")
        ffmpeg("-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-vf",
               f"scale=-2:{th},drawtext=font='Sans':text='{label}':x=8:y=8:fontsize=20"
               f":fontcolor=white:box=1:boxcolor=black@0.6", str(frames_dir / f"{k:02d}.png"))
    ffmpeg("-framerate", "1", "-i", str(frames_dir / "%02d.png"), "-vf",
           f"tile={cols}x{rows}:padding=6:color=0x111111", "-frames:v", "1", "-q:v", "3", str(dest))
    for f in frames_dir.iterdir():
        f.unlink()
    frames_dir.rmdir()
    return dest
