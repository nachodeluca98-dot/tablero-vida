"""Genera copys.md: un bloque por red.

Si el brief trae `copys.propio`, se respeta tal cual y solo se adapta al formato de cada red.
Si no, queda un borrador marcado [ESCRIBIR] para completarlo en la sesión con Claude
(que escribe con el estilo: al hueso, corto, sin tono comercial).
"""
from __future__ import annotations

from .config import Cover

REDES = {
    # red: (máx. hashtags, límite de caracteres del texto)
    "YouTube (video largo)": (3, 5000),
    "YouTube Shorts": (3, 100),
    "TikTok": (4, 2200),
    "Instagram Reels": (5, 2200),
}


def _tags(tags: list[str], n: int) -> str:
    clean = [t if t.startswith("#") else f"#{t}" for t in (tags or [])]
    return " ".join(clean[:n])


def build(cover: Cover) -> str:
    b = cover.brief
    c = b.get("copys") or {}
    titulo = b.get("titulo", cover.name)
    propio = (c.get("propio") or "").strip()
    nota = (c.get("nota") or "").strip()
    tags = c.get("hashtags") or []
    clips = [x["id"] for x in b.get("clips") or []]

    lines = [f"# Copys: {titulo}", ""]
    if nota:
        lines += [f"> Nota para el copy: {nota}", ""]
    if not propio:
        lines += ["> Borrador: completar los [ESCRIBIR] (al hueso, corto, a lo sumo un mini chiste).", ""]
    texto = propio or "[ESCRIBIR]"
    for red, (n_tags, limite) in REDES.items():
        lines.append(f"## {red}")
        if red.startswith("YouTube (video"):
            lines += [f"**Título:** {titulo}", "", "**Descripción:**", "", texto, "", _tags(tags, n_tags)]
        elif red == "YouTube Shorts":
            corto = texto if len(texto) <= limite - 20 else "[ESCRIBIR versión corta]"
            lines += [f"**Título:** {corto} {_tags(tags, 2)}".rstrip(), f"", f"Clips: {', '.join(clips) or '-'}"]
        else:
            lines += ["", texto, "", _tags(tags, n_tags)]
        lines.append("")
    return "\n".join(lines)


def write(cover: Cover) -> str:
    path = cover.out / "copys.md"
    if path.exists() and "[ESCRIBIR" not in path.read_text(encoding="utf-8"):
        return str(path) + " (ya estaba editado, no lo piso)"
    path.write_text(build(cover), encoding="utf-8")
    return str(path)
