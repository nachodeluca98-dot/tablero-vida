"""Reencuadre, texto, render final y previews."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import audio, look as look_mod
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
        return f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1[base]"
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
    lk = estilo.get("look") or {}
    layout = lk.get("layout") or {}
    bandas = layout.get("tipo") == "bandas"
    FW, FH = W, H  # cuadro final
    if bandas:
        # Video recortado al centro de las bandas negras; el movimiento se aplica solo a esa ventana
        W, H, vy, cy0, ch = look_mod.bandas_geom(layout, FW, FH, info.width, info.height)
        graph = (f"[0:v]crop=iw:{int(ch) // 2 * 2}:0:{int(cy0)},"
                 f"scale={W}:{H}:flags=lanczos,setsar=1[base]")
    else:
        graph = reframe_filter(W, H, job.reencuadre, info.width, info.height, estilo)
    if lk:
        grade = look_mod.grade_filters(lk)
        if grade:  # gradación sobre la fuente (más barato que sobre el 1080x1920)
            graph = graph.replace("[0:v]", f"[0:v]{','.join(grade)},", 1)
    fps = info.fps if str(estilo["video"]["fps"]) == "original" else float(estilo["video"]["fps"])
    chain = [f"fps={fps:g}"]
    golpes: list[float] = []
    segs: list[tuple[float, float]] = []
    cam = lk.get("camara") or {}
    if cam:
        segs = look_mod.segmentos_intensos(norm, cam)
    g = lk.get("golpes") or {}
    if g:
        golpes = look_mod.detectar_golpes(norm, g)
        if g.get("solo_en_intensos") and segs:
            golpes = [x for x in golpes if any(s <= x <= e for s, e in segs)]
    (tmp / f"{job.id}-analisis.txt").write_text(
        "intensos: " + ", ".join(f"{s:.1f}-{e:.1f}" for s, e in segs) + "\ngolpes: " + ", ".join(f"{x:.2f}" for x in golpes))
    if cam or golpes or float(lk.get("zoom_lento", 1.0)) > 1:
        # Supersampleo: el movimiento se calcula al doble de resolución y después se baja.
        # Así los pasos de 1 px quedan en medio px y el movimiento se ve fluido, no a saltitos.
        ss = int(lk.get("supersampleo", 2))
        SW, SH = W * ss, H * ss
        z = look_mod.zoom_expr(golpes, float(g.get("zoom", 0.0)), float(g.get("caida", 0.18)),
                               float(lk.get("zoom_lento", 1.0)), job.dur)
        I = look_mod.intensidad_expr(segs, float(cam.get("rampa", 2.5)))
        if cam:
            z = f"{z}+{float(cam.get('zoom', 0.04))}*({I})"
        chain.append(f"scale={SW}:{SH}:flags=lanczos")
        chain.append(f"scale=w='trunc({SW}*({z})/2)*2':h=-2:eval=frame:flags=bicubic")
        A = float(cam.get("deriva", 0.012)) * SW if cam else 0
        per = float(cam.get("periodo", 9.0))
        x = f"(iw-ow)/2+{A:.1f}*({I})*{look_mod.deriva_expr(per)}" if cam else "(iw-ow)/2"
        ay = float(cam.get("ancla_y", 0.5))  # 0 = zoom anclado arriba, 0.5 = centro
        y = (f"(ih-oh)*{ay}+{A * 0.6:.1f}*({I})*{look_mod.deriva_expr(per * 1.31, 2.1)}" if cam
             else f"(ih-oh)*{ay}")
        chain.append(f"crop={SW}:{SH}:x='{x}':y='{y}'")
        chain.append(f"scale={W}:{H}:flags=lanczos")
        chain += look_mod.intensidad_filters(lk, I)
        if g.get("flash"):
            en = "+".join(f"between(t,{x_:.3f},{x_ + 0.06:.3f})" for x_ in golpes) or "0"
            chain.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=white@{g['flash']}:t=fill:enable='{en}'")
    chain += look_mod.finish_filters(lk)
    extra_inputs: list[str] = []
    if bandas:
        graph += (f";[base]{','.join(chain)}[vid]"
                  f";color=c={layout.get('fondo', 'black')}:s={FW}x{FH}:r={fps:g}[bg]"
                  f";[bg][vid]overlay=0:{vy}:shortest=1[base1]")
        if layout.get("degrade_abajo"):
            scr = look_mod.scrim(FW, FH, tmp / f"scrim-abajo-{FW}x{FH}.png",
                                 float(layout.get("degrade_alto", 0.28)), float(layout["degrade_abajo"]), abajo=True)
            extra_inputs = ["-loop", "1", "-i", str(scr)]
            graph += ";[2:v]format=rgba[scr];[base1][scr]overlay=0:0:shortest=1:format=auto[base2]"
        else:
            extra_inputs = ["bandas"]  # marca: la cadena sigue desde [base2]
            graph = graph.replace("[base1]", "[base2]")
        ctx = dict(cover.brief.get("placa") or {})
        ctx.setdefault("titulo", cover.brief.get("titulo", ""))
        chain = look_mod.bandas_textos(layout, ctx, FW, FH, vy, H)
        W, H = FW, FH
    elif lk.get("placa"):
        # Degradé oscuro arriba mientras está la placa: el texto se lee sobre cualquier fondo
        t0, t1 = look_mod.placa_tiempos(lk)
        scr = look_mod.scrim(W, H, tmp / f"scrim-{W}x{H}.png", float(lk["placa"].get("scrim", 0.6)))
        extra_inputs = ["-loop", "1", "-i", str(scr)]
        graph += (f";[base]{','.join(chain)}[pre]"
                  f";[2:v]format=rgba,fade=t=in:st={t0}:d=0.5:alpha=1,fade=t=out:st={t1 - 0.5}:d=0.5:alpha=1[scr]"
                  f";[pre][scr]overlay=0:0:shortest=1:format=auto[base2]")
        chain = []
        ctx = dict(cover.brief.get("placa") or {})
        ctx.setdefault("titulo", cover.brief.get("titulo", ""))
        chain += look_mod.placas(lk, ctx, W, H, job.dur)
    chain += text_filters(job, W, H, estilo, tmp)
    if lk.get("fundido_in"):
        chain.append(f"fade=t=in:st=0:d={lk['fundido_in']}")
    if lk.get("fundido_out"):
        chain.append(f"fade=t=out:st={max(job.dur - lk['fundido_out'], 0):.3f}:d={lk['fundido_out']}")
    chain.append("format=yuv420p")
    graph += f";[{'base2' if extra_inputs else 'base'}]{','.join(chain)}[v]"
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
    ffmpeg("-ss", f"{job.start:.4f}", "-t", f"{job.dur:.4f}", "-i", str(cover.master), "-i", str(norm), *[a for a in extra_inputs if a != "bandas"],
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
