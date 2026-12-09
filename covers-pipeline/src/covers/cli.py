"""CLI: covers <comando> <nombre-cover>."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Optional

import typer

from . import audio, copys as copys_mod, video
from .config import INPUT, OUTPUT, fmt_tc, load_cover
from .media import check_tools, probe

app = typer.Typer(help="Pipeline de edición de covers. Los masters nunca se tocan: todo sale en output/.",
                  no_args_is_help=True, add_completion=False)


@app.command()
def doctor():
    """Verifica que estén instaladas las herramientas."""
    ok = True
    for name, where in check_tools().items():
        opcional = name == "rclone"
        mark = "✔" if where else ("·" if opcional else "✘")
        typer.echo(f" {mark} {name}: {where or ('no instalado (solo para fase 4)' if opcional else 'FALTA')}")
        ok &= bool(where) or opcional
    raise typer.Exit(0 if ok else 1)


@app.command()
def nuevo(cover: str):
    """Crea input/<cover>/ con un brief.yaml de plantilla."""
    d = INPUT / cover
    d.mkdir(parents=True, exist_ok=True)
    brief = d / "brief.yaml"
    if brief.exists():
        typer.echo(f"Ya existe {brief}")
        raise typer.Exit(1)
    shutil.copy(INPUT / "ejemplo" / "brief.yaml", brief)
    typer.echo(f"Listo. Copiá master.mp4 (y audio.wav si lo tenés) a {d} y editá {brief}")


@app.command()
def info(cover: str):
    """Muestra datos del master, sync del WAV y clips del brief."""
    c = load_cover(cover)
    i = probe(c.master)
    typer.echo(f"Master: {c.master.name}  {i.width}x{i.height}  {i.fps:.2f} fps  {fmt_tc(i.duration)}")
    if c.audio_wav:
        off = audio.resolve_offset(c, log=typer.echo)
        typer.echo(f"audio.wav: offset {off:+.3f} s")
    else:
        typer.echo("audio.wav: no hay (se usa el audio del master)")
    for j in video.jobs_for(c):
        aviso = ""
        if j.formato == "vertical" and not 15 <= j.dur <= 60:
            aviso = "  ← ojo: los Shorts conviene que duren entre 15 y 60 s"
        typer.echo(f" - {j.id}: {fmt_tc(j.start)} → {fmt_tc(j.end)} ({j.dur:.1f} s) {j.formato}/{j.reencuadre}{aviso}")
        for idea in j.ideas:
            typer.echo(f"     idea: {idea}")


def _render(cover: str, clip: Optional[str], preview: bool):
    c = load_cover(cover)
    offset = audio.resolve_offset(c, log=typer.echo)
    resumen = []
    for j in video.jobs_for(c, clip):
        if j.formato == "vertical" and not 15 <= j.dur <= 60:
            typer.echo(f"Aviso: {j.id} dura {j.dur:.1f} s (Shorts: 15–60 s)")
        typer.echo(f"{'Preview' if preview else 'Render'} {j.id} ({j.dur:.1f} s, {j.formato}/{j.reencuadre})...")
        out = video.render(c, j, offset, preview=preview)
        lufs = audio.measure(out)
        line = f"  → {out}  [{lufs['lufs']:.1f} LUFS, TP {lufs['true_peak']:.1f} dBTP]"
        if preview:
            sheet = video.keyframes(out, out.with_suffix(".jpg"), c.estilo["preview"]["frames_clave"], base=j.start)
            line += f"\n  → frames clave: {sheet}"
        typer.echo(line)
        resumen.append({"id": j.id, "archivo": str(out), **lufs})
    (c.out / ("previews" if preview else "") / "resumen.json").write_text(json.dumps(resumen, indent=2))


@app.command()
def preview(cover: str, clip: Optional[str] = typer.Option(None, help="id de un clip puntual")):
    """Preview liviano (baja resolución) + hoja de frames clave para validar."""
    _render(cover, clip, preview=True)


@app.command()
def render(cover: str, clip: Optional[str] = typer.Option(None, help="id de un clip puntual")):
    """Render final en alta calidad."""
    _render(cover, clip, preview=False)


@app.command()
def copys(cover: str):
    """Genera output/<cover>/copys.md."""
    typer.echo(copys_mod.write(load_cover(cover)))


@app.command()
def run(cover: str):
    """Render final de todo + copys. (La publicación llega en la fase 4 y siempre pide confirmación.)"""
    _render(cover, None, preview=False)
    copys(cover)


@app.command()
def limpiar(cover: str):
    """Borra los temporales de output/<cover>/.tmp."""
    tmp = OUTPUT / cover / ".tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    typer.echo("ok")


if __name__ == "__main__":
    app()
