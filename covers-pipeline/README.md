# covers-pipeline

Pipeline de edición de covers. Los masters son de solo lectura: todo sale en `output/<cover>/`.

## Instalación

Necesitás ffmpeg (con libass y fontconfig) y Python 3.10 o más nuevo.

```bash
pip install -e .
covers doctor
```

## Uso

```bash
covers nuevo <cover>          # crea input/<cover>/brief.yaml
# copiar master.mp4 (y audio.wav de Reaper, opcional) a input/<cover>/
covers info <cover>           # datos del master, sync del WAV y clips
covers preview <cover>        # previews livianos + hoja de frames clave (output/<cover>/previews/)
covers preview <cover> --clip short-01
covers render <cover>         # render final
covers copys <cover>          # output/<cover>/copys.md
covers run <cover>            # render + copys
```

## Qué hace (fase 1)

- **Clips** según el `brief.yaml` (`desde`/`hasta` en `mm:ss`).
- **Reencuadre**: `vertical` (1080x1920), `horizontal` (1920x1080) o `cuadrado`, con `centro` (crop) o `fondo-desenfocado`. Detecta videos de celular rotados.
- **Audio**: si hay `audio.wav`, reemplaza el audio de la cámara y lo **sincroniza solo** por correlación (o fijalo con `sync_audio: <segundos>`). Normaliza a -14 LUFS / -1 dBTP en dos pasadas, con limitador si la mezcla no llega, y hace fades cortos para que no haya clicks.
- **Textos** (`textos_propios`, o `textos` por clip) dentro de las safe zones verticales.
- **Copys**: borrador por red. Si ponés `copys.propio`, se respeta tal cual.
- El **estilo** sale de `presets/<preset>.yaml`. Un brief puede pisar valores con una clave `estilo:`.

Todavía no hace nada a tempo (fase 2), ni gráfica, intro u outro (fase 3), ni publicación (fase 4). La publicación siempre va a pedir confirmación.
