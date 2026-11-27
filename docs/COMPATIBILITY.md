# Compatibilidad multimedia y del estéreo

[← Volver al README](../README.md) · [Índice de documentación](README.md)

---

## 1. Objetivo

El perfil **Audio para el carro** busca la combinación más ampliamente aceptada por
estéreos SoundStream de 7" con USB/SD FAT32. El perfil **Video para el carro** usa
AVI Xvid + MP3, una de las combinaciones de video más compatibles en equipos
antiguos. La compatibilidad real depende del firmware y del modelo; la validación
técnica con FFprobe no sustituye una prueba en el hardware.

## 2. MP3 de audio

| Parámetro | Valor por defecto |
|---|---|
| Contenedor | MP3 (MPEG-1 Layer III) |
| Bitrate | CBR 320 kbps (256/192/128 configurables; VBR 0–9) |
| Frecuencia | 44 100 Hz (48 000 opcional) |
| Canales | 2 (estéreo; mono configurable) |
| Etiquetas | ID3v2.3 + ID3v1 |
| Carátula | JPEG ≤500×500, proporción conservada, sin ampliación |
| Nombre | Compatible Windows/FAT32, ≤120 caracteres |

La app comprueba con FFprobe el códec, bitrate del stream, frecuencia, canales,
duración y carátula; además lee los bytes `ID3` y la versión, y el bloque `TAG` de
ID3v1 al final. La evidencia real está en `docs/TESTING.md`.

### Formatos adicionales

- **M4A/AAC**: etiquetas y portada según soporte del contenedor; FFprobe valida.
- **OPUS**: 48 kHz; muchos equipos de auto no lo reproducen. FFmpeg no permite
  adjuntar una carátula en Ogg/Opus en esta configuración; se conservan etiquetas y
  se emite un aviso, sin declarar la portada como incrustada.
- **FLAC**: sin pérdidas en su codificación, pero no recupera la calidad perdida de
  la fuente de YouTube. Portada admitida por FFmpeg.
- **Original**: conserva el códec/contenedor de la fuente; puede no ser compatible
  con el estéreo. Si el contenedor no admite el reetiquetado se conserva el archivo
  y se informa.

### Nota honesta sobre "máxima calidad"

YouTube entrega normalmente Opus de ~130–160 kbps (o AAC según formato). Convertir a
MP3 320 kbps **no añade información**; se hace por compatibilidad. `best` conserva el
audio original, pero muchos estéreos de auto no lo leen.

## 3. AVI de video

| Parámetro | Valor |
|---|---|
| Contenedor | AVI |
| Video | MPEG-4 Parte 2 (`mpeg4`), etiqueta `XVID` |
| Pixel format | `yuv420p` |
| Audio | MP3 (`libmp3lame`) 192 kbps, 44 100 Hz, estéreo |
| Resolución | Hasta el máximo del perfil, proporción conservada, dimensiones pares |
| FPS | Conserva el origen o limita al máximo configurado; nunca aumenta |
| Metadatos | RIFF INFO: título, artista, año, comentario cuando el muxer lo admite |

Perfiles de resolución:

| Perfil | Caja máxima |
|---|---|
| Baja | 426×240 |
| Compatibilidad | 640×360 |
| Equilibrada | 854×480 |
| Alta | 1280×720 |

El escalado se calcula en Python (`compute_scale`). Si la fuente es menor, no se
amplía. `-q:v` controla la calidad de MPEG-4; el perfil por defecto usa 4.

### MP4

- Se prefiere H.264/AAC y hasta la resolución configurada.
- Si la fuente ya es MP4 H.264/AAC, se copia/remultiplexa sin recodificar.
- Si la fuente es H.264/AAC en otro contenedor, se remultiplexa a MP4.
- Si la fuente no es compatible, el trabajo **falla con un mensaje claro** salvo que
  el usuario active explícitamente `allow_transcode`. En ese caso se recodifica a
  H.264/AAC y se informa; no se cambia la extensión en silencio.
- El MP4 original opcional en modo AVI se conserva solo si la fuente es compatible;
  si no, se omite con un aviso.

## 4. FAT32 y nombres

- Límite por archivo: **4 GiB − 1 byte** (`4294967295`).
- La app estima antes de empezar y vuelve a comprobar el tamaño real antes de publicar.
- Nombres inválidos `<>:"/\|?*`, caracteres de control, nombres reservados
  (`CON`, `PRN`, `COM1`…) y puntos/espacios finales se sanean.
- Longitud máxima del nombre final: 120 caracteres, incluida la extensión.
- ASCII opcional para máxima compatibilidad.
- Organización:
  - `Artista - Canción.mp3`
  - `Artista/Canción.mp3`
  - `Artista/Álbum/03 - Canción.mp3`
  - `Playlist/Artista - Canción.ext`
- Los títulos externos nunca se usan como ruta sin sanear.

## 5. Destinos USB/SD

- Detección de montajes bajo `/run/media/$USER/`, `/media/$USER/`, `/media/` y `/mnt/`.
- No se asume que una carpeta cualquiera de `/mnt` sea extraíble; se comprueba el
  dispositivo y el punto de montaje.
- Se muestra filesystem, capacidad, uso, espacio libre y permisos.
- Se verifica escritura creando y borrando un archivo de prueba temporal.
- La escritura se hace en un directorio oculto del destino y se publica con
  renombrado atómico. No se escribe el archivo final mientras se convierte.
- Desconexiones, permisos insuficientes y falta de espacio generan error controlado;
  no se marca un archivo incompleto como válido.

## 6. Procedimiento recomendado para SoundStream 7"

1. Conecta el USB/SD al PC. Si es FAT32, verifica que tenga espacio.
2. En YTMusic Web elige **Audio para el carro**.
3. Descarga **una** canción MP3 y pruébala en el estéreo.
4. Elige **Video para el carro**, baja un video corto a 240p o 360p y conviértelo a
   AVI.
5. Copia el AVI al USB/SD y pruébalo físicamente. Si el equipo lo reproduce, sube la
   resolución/FPS gradualmente (480p, 720p) y comprueba de nuevo.
6. Para playlists largas, recuerda que la conversión AVI tarda y consume CPU; puedes
   cancelar y reintentar.
7. Si el equipo no lee un archivo, revisa el manual: algunos limitan resolución,
   bitrate, tamaño de archivo o número de carpetas.

No se garantiza compatibilidad con todos los modelos; la app documenta lo validado
técnicamente y lo pendiente de prueba física.

## 7. Casos que requieren atención

| Caso | Comportamiento |
|---|---|
| Fuente sin pista de audio | AVI/MP4 falla con error claro; no se inventa audio |
| Fuente vertical o resolución impar | Se escala a dimensiones pares sin distorsión |
| Fuente menor que el máximo | No se amplía |
| FPS de origen mayor | Se limita al máximo; no se duplica FPS |
| MP4 no H.264/AAC | Falla si no se autoriza recodificar |
| OPUS con carátula | Se conservan etiquetas; aviso de limitación |
| USB desconectado | Error controlado durante el trabajo; no se publica |
| FAT32 >4 GiB | Bloqueo antes de escribir y error al validar tamaño |
| Archivo existente | Política `skip`/`rename`/`replace`; reemplazo explícito |
| Cookies / edad | La web no maneja cookies por seguridad; usar el CLI |

## 8. Dependencias

- `yt-dlp` actualizado.
- FFmpeg/FFprobe con `libmp3lame`, `mpeg4`, AAC y, si se usa recodificación MP4,
  `libx264` o `libopenh264`.
- Deno es opcional pero recomendado por yt-dlp para resolver retos de YouTube; ver
  [`DENO.md`](DENO.md).
- `mutagen` opcional para el CLI en OPUS/FLAC; la web no depende de él.
