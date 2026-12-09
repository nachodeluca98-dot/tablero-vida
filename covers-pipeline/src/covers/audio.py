"""Sincronización del WAV de Reaper y normalización de loudness (loudnorm en dos pasadas)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from .config import Cover
from .media import ffmpeg, load_mono, run

SR_SYNC = 8000
HOP = 32  # 4 ms a 8 kHz


def _envelope(y: np.ndarray, sr: int = SR_SYNC, hop: int = HOP) -> np.ndarray:
    import librosa

    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    env = env - env.mean()
    return env / (env.std() + 1e-9)


def detect_offset(master: Path, wav: Path, ventana: float = 120.0) -> tuple[float, float]:
    """Devuelve (offset, confianza). offset = segundos del master donde empieza el WAV.

    master_t = wav_t + offset. Positivo: el WAV arranca después del inicio del video.
    """
    a = _envelope(load_mono(master, SR_SYNC, dur=ventana))
    b = _envelope(load_mono(wav, SR_SYNC, dur=ventana))
    n = len(a) + len(b)
    nfft = 1 << (n - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(a, nfft) * np.conj(np.fft.rfft(b, nfft)), nfft)
    corr = np.concatenate([corr[-(len(b) - 1):], corr[: len(a)]])  # lags -(len b - 1) .. len a - 1
    i = int(np.argmax(corr))
    lag = i - (len(b) - 1)
    peak = corr[i]
    conf = float(peak / (np.sort(corr)[-50:-1].mean() + 1e-9)) if len(corr) > 60 else 0.0
    coarse = lag * HOP / SR_SYNC
    return _refine(master, wav, coarse), conf


def _refine(master: Path, wav: Path, coarse: float, rango: float = 0.04) -> float:
    """Afina el offset a ~1 ms buscando alrededor de la estimación gruesa."""
    sr, hop = 16000, 16
    t0 = max(coarse, 0.0) + 5.0  # 5 s adentro de la zona donde se superponen
    a = _envelope(load_mono(master, sr, start=t0, dur=30), sr, hop)
    b = _envelope(load_mono(wav, sr, start=t0 - coarse - rango, dur=30 + 2 * rango), sr, hop)
    step = hop / sr
    n = int(2 * rango / step)
    scores = [float(np.dot(a, b[k:k + len(a)])) for k in range(n + 1) if k + len(a) <= len(b)]
    if not scores:
        return coarse
    k = int(np.argmax(scores))
    return coarse + rango - k * step


def resolve_offset(cover: Cover, log=print) -> float:
    if not cover.audio_wav:
        return 0.0
    cache = cover.tmp / "sync.json"
    setting = cover.brief.get("sync_audio", "auto")
    if setting != "auto":
        return float(setting)
    stamp = [cover.master.stat().st_mtime, cover.audio_wav.stat().st_mtime]
    if cache.exists():
        data = json.loads(cache.read_text())
        if data.get("stamp") == stamp:
            return data["offset"]
    offset, conf = detect_offset(cover.master, cover.audio_wav)
    log(f"Sync automático del audio.wav: offset {offset:+.3f} s (confianza {conf:.1f})")
    if conf < 1.5:
        log("  Ojo: confianza baja. Revisá el preview o fijá `sync_audio: <segundos>` en el brief.")
    cache.write_text(json.dumps({"offset": offset, "conf": conf, "stamp": stamp}))
    return offset


def extract_segment(cover: Cover, start: float, dur: float, dest: Path, offset: float) -> Path:
    """Saca [start, start+dur) en tiempo del master, del WAV (si hay) o del audio del master."""
    sr = str(cover.estilo["audio"]["sample_rate"])
    if cover.audio_wav:
        src_t = start - offset
        pad = max(0.0, -src_t)
        args = ["-ss", f"{max(src_t, 0):.4f}", "-t", f"{dur - pad:.4f}", "-i", str(cover.audio_wav)]
        af = [f"adelay={int(pad * 1000)}:all=1"] if pad > 0 else []
    else:
        args = ["-ss", f"{start:.4f}", "-t", f"{dur:.4f}", "-i", str(cover.master)]
        af = []
    af.append(f"apad=whole_dur={dur:.4f}")  # si el WAV es más corto, completa con silencio
    ffmpeg(*args, "-vn", "-af", ",".join(af), "-ac", "2", "-ar", sr, "-c:a", "pcm_s24le", str(dest))
    return dest


AAC_MARGEN = 0.5  # dB extra de headroom: el AAC suma picos entre muestras


def _measure_json(src: Path, target: str) -> dict:
    proc = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(src), "-af",
                f"loudnorm={target}:print_format=json", "-f", "null", "-"])
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
    if not m:
        raise RuntimeError("loudnorm no devolvió mediciones")
    return json.loads(m.group(0))


def loudnorm(src: Path, dest: Path, estilo: dict, fades: bool = True) -> dict:
    """Normaliza a LUFS objetivo con true peak máximo.

    Si con ganancia lineal el pico se pasaría del techo (mezcla muy dinámica o muy baja),
    primero aplica ganancia (con 2 dB de sobra) + limitador y recién después loudnorm lineal: así nunca cae
    en el modo dinámico de loudnorm, que bombea y no llega al objetivo.
    """
    a = estilo["audio"]
    tp = float(a["true_peak"]) - AAC_MARGEN
    target = f"I={a['lufs']}:TP={tp}:LRA={a['lra']}"
    meas = _measure_json(src, target)
    gain = float(a["lufs"]) - float(meas["input_i"])
    if float(meas["input_tp"]) + gain > tp:
        limited = src.with_name(src.stem + "-lim.wav")
        techo = 10 ** ((tp - 0.3) / 20)
        ffmpeg("-i", str(src), "-af",
               f"volume={gain + 2:.2f}dB,alimiter=limit={techo:.4f}:level=false:attack=1:release=60",
               "-ar", str(a["sample_rate"]), "-c:a", "pcm_s24le", str(limited))
        src = limited
        meas = _measure_json(src, target)
    chain = [
        f"loudnorm={target}:measured_I={meas['input_i']}:measured_TP={meas['input_tp']}"
        f":measured_LRA={meas['input_lra']}:measured_thresh={meas['input_thresh']}"
        f":offset={meas['target_offset']}:linear=true"
    ]
    if fades:
        dur = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                         "-of", "csv=p=0", str(src)]).stdout)
        if a.get("fade_in"):
            chain.append(f"afade=t=in:d={a['fade_in']}")
        if a.get("fade_out"):
            chain.append(f"afade=t=out:st={max(dur - a['fade_out'], 0):.3f}:d={a['fade_out']}")
    ffmpeg("-i", str(src), "-af", ",".join(chain), "-ar", str(a["sample_rate"]), "-c:a", "pcm_s24le", str(dest))
    return meas


def measure(path: Path) -> dict:
    proc = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-af",
                "loudnorm=print_format=json", "-f", "null", "-"])
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
    meas = json.loads(m.group(0))
    return {"lufs": float(meas["input_i"]), "true_peak": float(meas["input_tp"])}
