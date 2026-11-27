# YTMusic Web

Aplicación web local para descargar, convertir, etiquetar y organizar audio y video de
YouTube cuyo uso esté autorizado. Está pensada especialmente para un estéreo
SoundStream de 7" en un Chevrolet Sail (USB/SD, normalmente FAT32), pero permite
otros formatos, calidades y destinos.

El proyecto conserva el CLI original `ytmusic.py` y añade una interfaz web moderna
servida solo en `127.0.0.1`, sin frameworks, CDN ni dependencias Python externas.

> Respetar los derechos de autor y las condiciones de YouTube. Descarga únicamente
> contenido que tengas autorización para descargar.

![Interfaz de YTMusic Web](docs/assets/ui-dark-full.png)

## Características

- **Interfaz web local** con tema oscuro por defecto, claro y modo sistema.
- Análisis asíncrono de videos, playlists, canales y enlaces de YouTube Music.
- Lista con miniaturas, duración, disponibilidad y filtro por título/artista/canal.
- Todas las entradas disponibles seleccionadas por defecto; clic, barra espaciadora,
  flechas, todo/nada/invertir y selección de resultados visibles.
- Perfiles rápidos: audio para el carro, video para el carro, máxima fidelidad,
  video original, descarga completa y personalizado.
- Audio MP3 CBR 320/256/192/128 o VBR 0–9, M4A/AAC, OPUS, FLAC y original.
- Etiquetas ID3v2.3 + ID3v1 en MP3, carátula JPEG de hasta 500×500 px y metadatos
  completos cuando están disponibles. MusicBrainz/Cover Art Archive opcional.
- Video AVI Xvid + MP3 192 kbps, hasta 720p y 30 FPS por defecto, sin ampliar la
  resolución de origen; MP4 con copia sin recodificar cuando la fuente es H.264/AAC.
- Progreso global y por canción con velocidad, ETA, etapa y registro incremental.
- Cancelación segura de procesos, reintento de fallidas, resumen exportable y
  apertura de la carpeta final.
- Detección de montajes Linux, espacio libre, navegador de carpetas y protección
  FAT32 de 4 GiB por archivo.
- Organización plana, por artista, por artista/álbum o por playlist; nombres ASCII
  opcionales y política de duplicados explícita.
- Servidor estrictamente local con token CSRF, Host/Origin, límites de cuerpo y
  rutas estáticas validadas.

## Requisitos

- Linux.
- Python 3.10 o posterior (probado con 3.15.2).
- [`yt-dlp`](https://github.com/yt-dlp/yt-dlp) en `PATH`.
- FFmpeg y FFprobe en `PATH`.
- Opcional: `deno` para mejorar la extracción de formatos de YouTube.
- Opcional: `mutagen` para carátulas en formatos que FFmpeg no cubre.
- No se requieren paquetes Python adicionales.

Comprobación rápida:

```bash
python3 ytmusic.py --check
python3 ytmusic_web.py --check-deps
```

Si aparece un aviso de JavaScript runtime, instala `deno` de forma voluntaria. La
aplicación continúa con los formatos disponibles; no se instala nada automáticamente.

## Ejecución web

```bash
./ytmusic-web
# o
python3 ytmusic_web.py
```

Opciones:

```bash
./ytmusic-web --port 8765
./ytmusic-web --no-browser
./ytmusic-web --debug
./ytmusic-web --help
./ytmusic-web --check-deps
```

La aplicación abre `http://127.0.0.1:8765/` en el navegador predeterminado salvo
`--no-browser`. Escucha solo en loopback. Pulsa `Ctrl+C` para detener el servidor;
se cancelan los trabajos activos y se termina el grupo de procesos de FFmpeg/yt-dlp.

### Acceso directo en GNOME/KDE

```bash
install -m 755 ytmusic-web ~/.local/bin/ytmusic-web
install -m 644 ytmusic-web.desktop ~/.local/share/applications/ytmusic-web.desktop
update-desktop-database ~/.local/share/applications 2>/dev/null || true
```

El archivo `.desktop` usa `Exec=ytmusic-web`, por lo que el lanzador debe estar en
`PATH` (por ejemplo `~/.local/bin`). No contiene rutas del entorno de desarrollo.

## Uso del CLI heredado

El CLI no ha cambiado de comportamiento:

```bash
./ytmusic.py "https://youtu.be/VIDEO"
./ytmusic.py -o /run/media/$USER/USB/Musica --playlist "URL_DE_PLAYLIST"
./ytmusic.py --enrich "https://music.youtube.com/watch?v=..."
./ytmusic.py -b urls.txt --ascii -o /run/media/$USER/USB/Musica
./ytmusic.py --cookies-from-browser firefox "https://youtu.be/VIDEO"
./ytmusic.py --check
```

Formatos del CLI: `mp3` (por defecto), `m4a`, `opus`, `flac` y `best`. Conserva
`--cover/--no-cover`, `--enrich`, `--folder-by-artist`, `--archive`, cookies,
`--limit-rate`, `--dry-run`, `--verbose` y `--ascii`.

## Flujo de uso web

1. Pega una URL de video, playlist o canal y pulsa **Analizar**.
2. Revisa la lista; puedes filtrar y deseleccionar con clic o espacio.
3. Elige un perfil rápido o ajusta formato, calidad, metadatos, organización y destino.
4. Comprueba el espacio libre y pulsa **Descargar**.
5. Sigue el progreso global, por canción y el registro; puedes cancelar de forma segura.
6. Al terminar, abre la carpeta, exporta el resumen o reintenta solo las fallidas.

La interfaz mantiene el trabajo en el servidor aunque cierres o recargues la pestaña.
Al recargar recupera el trabajo activo (mientras el servidor siga en marcha) y el
último resumen disponible.

## Perfiles

| Perfil | Salida |
|---|---|
| Audio para el carro | MP3 CBR 320 kbps, 44,1 kHz, estéreo, ID3v2.3+ID3v1, carátula ≤500 px |
| Video para el carro | AVI Xvid, MP3 192 kbps, hasta 720p/30 FPS |
| Máxima fidelidad | Audio original sin recodificar cuando sea posible |
| Video original | MP4 H.264/AAC hasta 720p, copia sin recodificar si es posible |
| Descarga completa | AVI + MP3 320 + conservar MP4 original |
| Personalizado | Control manual de todos los parámetros |

Los perfiles rellenan los controles y pueden modificarse después. Convertir audio de
YouTube a MP3 320 o FLAC no recupera la calidad perdida en la fuente; se usa por
compatibilidad.

## Configuración y datos

Respeta XDG:

```text
~/.config/ytmusic-web/settings.json    # preferencias (escritura atómica, 0600)
~/.local/share/ytmusic-web/downloads.json  # historial de salidas validadas
~/.cache/ytmusic-web/musicbrainz/    # caché opcional de MusicBrainz
~/.cache/ytmusic-web/app.log         # log operativo rotado (1 MiB × 3)
```

El destino por defecto es `~/Music`. La aplicación no guarda cookies, tokens ni
credenciales. Las cookies del navegador solo están disponibles en el CLI, de forma
explícita, mediante `--cookies` o `--cookies-from-browser`; la interfaz web no las
solicita ni las almacena.

## Seguridad

- Escucha exclusivamente en `127.0.0.1`.
- Token de sesión/CSRF en cabecera `X-YTMusic-Token`; validación de `Host`, `Origin`
  y `Referer`; sin CORS.
- Límite de cuerpo JSON (2 MiB), máximo 1000 entradas, límites de inspección.
- Sin `shell=True`; yt-dlp y FFmpeg se ejecutan con listas de argumentos.
- Rutas estáticas en lista blanca y protección contra traversal.
- Navegador de carpetas restringido a raíces locales; creación de carpetas validada.
- Escritura en staging oculta del destino, validación con FFprobe y publicación atómica.
- Los archivos solo se registran como válidos después de comprobarlos y publicarlos.

No expongas este servidor a la red local ni a Internet. El token se inyecta en la
página inicial y está pensado para un uso local de un único usuario.

## Pruebas

Suite normal (sin red, con FFmpeg sintético):

```bash
python3 -m unittest discover -s tests -v
```

Prueba real opcional autorizada (Big Buck Bunny, Blender Foundation, CC BY 3.0):

```bash
YTMWEB_REAL_TESTS=1 python3 -m unittest -v tests.test_real_network
```

La evidencia de las ejecuciones reales, comandos FFprobe y resultados está en
[`docs/TESTING.md`](docs/TESTING.md). La validación física en un estéreo SoundStream
y en una unidad USB/SD real queda pendiente y se documenta como tal.

## Documentación

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- [`docs/API.md`](docs/API.md)
- [`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md)
- [`docs/TESTING.md`](docs/TESTING.md)
- [`PLAN.md`](PLAN.md) y [`PROGRESS.md`](PROGRESS.md)
- [`CHANGELOG.md`](CHANGELOG.md)

## Problemas frecuentes

**Faltan dependencias / la UI no permite descargar.**
Comprueba `python3 ytmusic_web.py --check-deps` y que `yt-dlp`, `ffmpeg` y
`ffprobe` estén en `PATH`. Reinicia el servidor después de instalarlos.

**YouTube no ofrece todas las calidades.**
Puede faltar `deno` o cambiar la extracción de YouTube. Actualiza `yt-dlp`. La app
muestra el aviso y sigue con lo disponible; no oculta la degradación.

**Un formato no suena en el estéreo.**
Prueba primero un MP3 del perfil de audio para el carro. Para video, AVI Xvid es la
opción más compatible; verifica un archivo antes de convertir una playlist completa.
Algunos equipos limitan resolución, bitrate o tamaño.

**La carátula no aparece en OPUS.**
FFmpeg no admite adjuntar portada en OPUS/Ogg en esta configuración. La app conserva
las etiquetas y muestra un aviso; no declara la carátula como incrustada. Instalar
`mutagen` no es obligatorio y no está integrado en esta versión web.

**No se pueden descargar videos privados o con restricción de edad.**
La interfaz web no maneja cookies por seguridad. Usa el CLI con cookies si tienes
autorización para acceder a ese contenido.

**El puerto está ocupado.**
Usa `--port 8766` u otro puerto libre. Si ya hay una instancia de YTMusic Web en el
puerto, el lanzador informa y abre la existente.

## Licencia y uso

Este repositorio no incluye contenido multimedia. El uso de yt-dlp, FFmpeg y de
cualquier contenido descargado está sujeto a sus respectivas licencias y a las
condiciones de YouTube. El proyecto no concede derechos sobre el contenido.
