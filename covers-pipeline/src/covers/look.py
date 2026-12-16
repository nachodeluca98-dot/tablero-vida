"""Look visual (gradación, grano, viñeta), placas de título y golpes a tempo.

Todo se controla desde la clave `look:` del preset. Si el preset no trae `look`, no se aplica nada.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np


def _q(text: str) -> str:
    return text.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:").replace("%", "\\%")


def _font(name: str) -> str:
    """Resuelve 'Familia:style=Peso' al archivo con fc-match (más confiable que font= en drawtext)."""
    from .config import ROOT

    if Path(name).suffix.lower() in (".ttf", ".otf") and not Path(name).is_absolute():
        name = str(ROOT / name)
    if Path(name).suffix.lower() not in (".ttf", ".otf"):
        import shutil
        import subprocess

        if shutil.which("fc-match"):
            r = subprocess.run(["fc-match", "-f", "%{file}", name], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip():
                name = r.stdout.strip()
    if Path(name).suffix.lower() in (".ttf", ".otf"):
        return f"fontfile='{_q(name)}'"
    return f"font='{name.split(':')[0]}'"


def espaciar(texto: str, n: int) -> str:
    """Tracking amplio a mano (drawtext no tiene letter-spacing)."""
    if n <= 0:
        return texto
    sep = "\u2009" * n          # espacio fino: tracking prolijo sin abrir de más
    return "\u2002\u2002".join(sep.join(word) for word in texto.split(" "))


def _resolver_fuente(name: str) -> str | None:
    f = _font(name)
    if f.startswith("fontfile="):
        return f[len("fontfile='"):-1].replace("\\:", ":")
    return None


def medir(texto: str, size: int, fuente: str) -> int | None:
    """Ancho real del texto en px con la fuente (PIL). None si no se puede medir."""
    try:
        from PIL import ImageFont
    except ImportError:
        return None
    path = _resolver_fuente(fuente)
    if not path:
        return None
    font = ImageFont.truetype(path, size)
    return int(font.getlength(texto))


def ajustar(texto: str, size: int, ancho: int, factor: float = 0.62, fuente: str | None = None) -> int:
    """Achica la fuente si el texto no entra en `ancho` px (medido con la fuente si se puede)."""
    if fuente:
        w = medir(texto, size, fuente)
        if w:
            return int(size * min(1.0, ancho / w))
    est = sum(0.22 if ch in "\u2009" else 0.5 if ch == "\u2002" else factor for ch in texto) * size
    return int(size * min(1.0, ancho / max(est, 1)))


def grade_filters(look: dict) -> list[str]:
    out = []
    g = look.get("gradacion") or {}
    if g.get("apagar_verde"):
        # Pared verde -> gris carbón sin recortar nada (más robusto que un chroma key con luz despareja)
        out.append("huesaturation=colors=g:saturation=-0.9:intensity=-0.45:strength=8")
        out.append("huesaturation=hue=-35:colors=g:saturation=-0.3:strength=4")
    if g.get("verde_saturacion"):
        out.append(f"huesaturation=colors=g:saturation={g['verde_saturacion']}:strength=6")
    if g.get("eq"):
        out.append(f"eq={g['eq']}")
    if g.get("colorbalance"):
        out.append(f"colorbalance={g['colorbalance']}")
    if g.get("curvas"):
        out.append(f"curves={g['curvas']}")
    return out


def finish_filters(look: dict) -> list[str]:
    out = []
    if look.get("vineta") and not (look.get("efectos_intensos") or {}).get("vineta"):
        out.append(f"vignette=angle={look['vineta']}")
    if look.get("grano"):
        out.append(f"noise=alls={int(look['grano'])}:allf=t")
    return out


def detectar_golpes(wav: Path, cfg: dict) -> list[float]:
    """Acentos fuertes de la música (en segundos relativos al clip)."""
    import librosa

    y, sr = librosa.load(str(wav), sr=22050, mono=True)
    env = librosa.onset.onset_strength(y=y, sr=sr)
    frames = librosa.onset.onset_detect(onset_envelope=env, sr=sr, units="frames")
    if len(frames) == 0:
        return []
    fuerza = env[frames]
    umbral = np.percentile(fuerza, float(cfg.get("percentil", 92)))
    cand = sorted(((float(f), float(s)) for f, s in zip(librosa.frames_to_time(frames, sr=sr), fuerza)
                   if s >= umbral), key=lambda x: -x[1])
    sep, elegidos = float(cfg.get("separacion_min", 2.0)), []
    for t, _ in cand:
        if all(abs(t - e) >= sep for e in elegidos):
            elegidos.append(t)
        if len(elegidos) >= int(cfg.get("max", 40)):
            break
    return sorted(elegidos)


def zoom_expr(golpes: list[float], amt: float, decay: float, base_zoom: float, dur: float) -> str:
    """Expresión de escala por frame: zoom lento de fondo + punch-in que decae en cada golpe."""
    T = "if(isnan(t),0,t)"  # en la configuración inicial t vale NAN
    partes = [f"{base_zoom - 1:.4f}*{T}/{dur:.3f}"] if base_zoom > 1 else []
    for g in golpes:
        # if() y no between()*exp(): antes del golpe exp() da infinito y 0*inf = NaN
        ataque = 0.07  # sube en 70 ms en vez de saltar: se siente como un empujón, no un corte
        partes.append(f"if(between({T},{g:.3f},{g + 4 * decay:.3f}),"
                      f"{amt}*(1-exp(-({T}-{g:.3f})/{ataque}))*exp(-({T}-{g:.3f})/{decay}),0)")
    return "1+" + "+".join(partes) if partes else "1"


def scrim(W: int, H: int, dest: Path, alto: float = 0.34, opacidad: float = 0.6, abajo: bool = False) -> Path:
    """Degradé negro->transparente arriba, para que el texto se lea sobre cualquier fondo."""
    from .media import ffmpeg

    h = int(H * alto)
    y = np.linspace(0, 1, h)
    a = (opacidad * (1 - y) ** 1.8 * 255).astype(np.uint8)  # caída suave, sin borde
    img = np.zeros((H, W, 4), np.uint8)
    if abajo:
        img[H - h:, :, 3] = a[::-1][:, None]
    else:
        img[:h, :, 3] = a[:, None]
    raw = dest.with_suffix(".rgba")
    raw.write_bytes(img.tobytes())
    ffmpeg("-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-i", str(raw), "-frames:v", "1", str(dest))
    raw.unlink()
    return dest


def placa_tiempos(look: dict) -> tuple[float, float]:
    p = look.get("placa") or {}
    return float(p.get("desde", 0.6)), float(p.get("hasta", 5.5))


def placas(look: dict, ctx: dict, W: int, H: int, dur: float) -> list[str]:
    """Placa de título al inicio. ctx: titulo, artista, creditos. Pensada para leerse en un celular."""
    p = look.get("placa") or {}
    if not p:
        return []
    out = []
    esc = W / 1080
    color = p.get("color", "white")
    acento = p.get("acento", "white")
    t0, t1 = placa_tiempos(look)
    fade = 0.5
    alpha = (f"if(lt(t,{t0}),0,if(lt(t,{t0 + fade}),(t-{t0})/{fade},"
             f"if(lt(t,{t1 - fade}),1,if(lt(t,{t1}),({t1}-t)/{fade},0))))")
    y0 = int(H * float(p.get("posicion_y", 0.09)))
    zona = int(W * 0.82)  # libre el borde derecho (botones de las apps)
    cx = f"{int(W * 0.05)}+({zona}-text_w)/2"
    sombra = (f":shadowcolor=black@0.55:shadowx=0:shadowy={max(2, int(3 * esc))}"
              f":borderw={max(1, int(2 * esc))}:bordercolor=black@0.35")
    lineas = [
        (ctx.get("artista", "").upper(), p.get("fuente_artista", "Inter:style=SemiBold"), int(p.get("tamano_artista", 44)), acento, 4),
        (ctx.get("titulo", "").upper(), p.get("fuente_titulo", "Inter:style=Bold"), int(p.get("tamano_titulo", 96)), color, 1),
        (ctx.get("creditos", ""), p.get("fuente_creditos", "Inter:style=Medium"), int(p.get("tamano_creditos", 42)), color, 0),
    ]
    y = y0
    for i, (txt, fuente, size, col, track) in enumerate(lineas):
        if not txt:
            continue
        txt = espaciar(txt, track)
        size = ajustar(txt, int(size * esc), zona, 0.66)
        out.append(f"drawtext={_font(fuente)}:text='{_q(txt)}':fontsize={size}:fontcolor={col}"
                   f":alpha='{alpha}':x={cx}:y={y}{sombra}")
        y += int(size * 1.35)
        if i == 1:  # línea fina bajo el título
            lw = int(W * 0.16)
            out.append(f"drawbox=x={int(W * 0.05) + (zona - lw) // 2}:y={y}:w={lw}:h={max(3, int(3 * esc))}"
                       f":color={acento}@0.9:t=fill:enable='between(t,{t0 + 0.25},{t1 - 0.25})'")
            y += int(30 * esc)
    tag = p.get("marca")
    if tag:  # firma chica que queda todo el video
        out.append(f"drawtext={_font(p.get('fuente_creditos', 'Inter:style=Medium'))}:text='{_q(espaciar(tag.upper(), 2))}'"
                   f":fontsize={int(30 * esc)}:fontcolor={color}@0.8:x={int(W * 0.06)}:y={int(H * 0.05)}"
                   f":enable='gte(t,{t1})'{sombra}")
    return out


def segmentos_intensos(wav: Path, cfg: dict) -> list[tuple[float, float]]:
    """Tramos de mayor energía (estribillos, breakdowns): ahí va el movimiento de cámara."""
    import librosa

    y, sr = librosa.load(str(wav), sr=22050, mono=True)
    hop = 512
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    win = max(1, int(float(cfg.get("suavizado", 2.0)) * sr / hop))
    rms = np.convolve(rms, np.ones(win) / win, mode="same")
    umbral = np.percentile(rms, float(cfg.get("percentil", 65)))
    on = rms >= umbral
    t = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=hop)
    segs, start = [], None
    for ti, v in zip(t, on):
        if v and start is None:
            start = ti
        elif not v and start is not None:
            segs.append([start, ti])
            start = None
    if start is not None:
        segs.append([start, float(t[-1])])
    # unir huecos cortos y descartar tramos chiquitos
    merged = []
    for s, e in segs:
        if merged and s - merged[-1][1] < float(cfg.get("unir", 3.0)):
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged if e - s >= float(cfg.get("min_dur", 4.0))]


def intensidad_expr(segs: list[tuple[float, float]], rampa: float) -> str:
    """0..1 por frame con entrada y salida suaves (smoothstep), nada de rampas lineales."""
    T = "if(isnan(t),0,t)"
    if not segs:
        return "0"
    partes = []
    for s, e in segs:
        u = f"min(clip(({T}-{s:.2f})/{rampa},0,1),clip(({e:.2f}-{T})/{rampa},0,1))"
        partes.append(f"if(between({T},{s:.2f},{e:.2f}),{u}*{u}*(3-2*{u}),0)")
    return "+".join(partes)


def deriva_expr(periodo: float, fase: float = 0.0) -> str:
    """Movimiento orgánico: suma de ondas lentas con períodos no múltiplos (no se nota el patrón)."""
    T = "if(isnan(t),0,t)"
    p = periodo
    return (f"(0.55*sin(2*PI*{T}/{p:.2f}+{fase:.2f})+0.30*sin(2*PI*{T}/{p * 0.613:.2f}+{fase + 1.7:.2f})"
            f"+0.15*sin(2*PI*{T}/{p * 0.377:.2f}+{fase + 0.4:.2f}))")


def bandas_geom(layout: dict, W: int, H: int, src_w: int, src_h: int) -> tuple[int, int, int, float, float]:
    """(ancho, alto, y, recorte_y0, recorte_alto) del video dentro del cuadro con bandas.

    recorte_arriba / recorte_abajo: fracción del alto de la fuente que se saca arriba y abajo.
    """
    arriba = float(layout.get("recorte_arriba", 0.0))
    abajo = float(layout.get("recorte_abajo", 0.0))
    ch = src_h * (1 - arriba - abajo)
    vw = W
    vh = min(H, int(W * ch / src_w)) // 2 * 2
    if layout.get("alinear") == "abajo":
        y = H - vh
    else:
        y = int((H - vh) / 2) // 2 * 2
    return vw, vh, y, src_h * arriba, ch


def bandas_textos(layout: dict, ctx: dict, W: int, H: int, vy: int, vh: int) -> list[str]:
    """Textos fijos en las bandas (como el reel de Golem): título arriba, banda abajo."""
    esc = W / 1080
    fade = (f"if(lt(t,{layout.get('texto_desde', 0.3)}),0,"
            f"min(1,(t-{layout.get('texto_desde', 0.3)})/{layout.get('texto_fade', 0.8)}))")
    sombra = f":shadowcolor=black@0.6:shadowx=0:shadowy={max(2, int(3 * esc))}"
    out = []
    lim = int(H * (1 - float(layout.get("margen_inferior", 0.12))))
    if layout.get("abajo_sobre_video"):
        abajo = (lim - int(H * float(layout.get("alto_texto_abajo", 0.10))), lim)
    else:
        abajo = (vy + vh, lim)
    zonas = {"arriba": (0, vy), "abajo": abajo}
    for zona, (z0, z1) in zonas.items():
        lineas = []
        for item in layout.get(zona) or []:
            txt = str(item["texto"]).format(**ctx)
            if item.get("mayusculas", True):
                txt = txt.upper()
            txt = espaciar(txt, int(item.get("tracking", 1)))
            size = ajustar(txt, int(int(item.get("tamano", 80)) * esc), int(W * float(item.get("ancho_max", 0.86))), 0.66,
                           item.get("fuente", "Inter:style=Bold"))
            lineas.append((txt, size, item))
        if not lineas:
            continue
        gap = int(18 * esc)
        alto = sum(int(s * 1.0) for _, s, _ in lineas) + gap * (len(lineas) - 1)
        y = z0 + max(0, (z1 - z0 - alto) // 2)
        for txt, size, item in lineas:
            col = item.get("color", "white")
            out.append(f"drawtext={_font(item.get('fuente', 'Inter:style=Bold'))}:text='{_q(txt)}':fontsize={size}"
                       f":fontcolor={col}:alpha='{fade}':x=(w-text_w)/2:y={y}{sombra}")
            y += size + gap
    return out


def intensidad_filters(look: dict, I: str) -> list[str]:
    """Color y viñeta que crecen en los tramos intensos (por frame, suave)."""
    e = look.get("efectos_intensos") or {}
    if not e or I == "0":
        return []
    out = []
    c, sat, br = float(e.get("contraste", 0.08)), float(e.get("saturacion", 0.12)), float(e.get("brillo", 0.0))
    out.append(f"eq=contrast='1+{c}*({I})':saturation='1+{sat}*({I})':brightness='{br}*({I})':eval=frame")
    if e.get("vineta"):
        base = str(look.get("vineta", "PI/4.3"))
        out.append(f"vignette=angle='{base}+{float(e['vineta'])}*({I})':eval=frame")
    return out
