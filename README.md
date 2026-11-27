<div align="center">

<img src="web/favicon.svg" width="92" alt="YTMusic Web">

# YTMusic Web

**Descarga, convierte, etiqueta y organiza audio y vídeo de YouTube desde una interfaz web local.**

[![Tests](https://github.com/DilsonZM/YTMusicWeb/actions/workflows/tests.yml/badge.svg)](https://github.com/DilsonZM/YTMusicWeb/actions/workflows/tests.yml)
[![GitHub](https://img.shields.io/badge/GitHub-DilsonZM%2FYTMusicWeb-181717?logo=github&logoColor=white)](https://github.com/DilsonZM/YTMusicWeb)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Linux](https://img.shields.io/badge/Platform-Linux-FCC624?logo=linux&logoColor=black)](#requisitos)
[![yt-dlp](https://img.shields.io/badge/yt--dlp-required-FF0000?logo=youtube&logoColor=white)](https://github.com/yt-dlp/yt-dlp)
[![FFmpeg](https://img.shields.io/badge/FFmpeg-required-007808?logo=ffmpeg&logoColor=white)](https://ffmpeg.org/)
[![Estado](https://img.shields.io/badge/Estado-1.1.0-ff647c)](CHANGELOG.md)

[Características](#características) · [Inicio rápido](#inicio-rápido) · [CLI](#cli-heredado) · [Arquitectura](#arquitectura) · [Pruebas](#pruebas) · [Documentación](#documentación)

</div>

---

Aplicación web local para preparar música y vídeo destinados a un estéreo de auto
**SoundStream de 7" en un Chevrolet Sail** (USB/SD, normalmente FAT32), aunque admite
otros destinos, formatos y calidades. Conserva el CLI original `ytmusic.py`.

> **Uso responsable:** descarga únicamente contenido que tengas autorización para
> descargar. El proyecto no afilia ni representa a YouTube, Google, Blender Foundation
> ni a los fabricantes de estéreos.

<p align="center">
  <img src="docs/assets/v1.1.0/after/desktop/01-playlist-53.png" alt="Lista unificada de YTMusic Web 1.1.0 con 53 canciones" width="1100">
</p>

<p align="center"><sub>Lista única con selección, estado y destino visible · 1366×768</sub></p>

> Capturas de la validación de 1.1.0. El diagnóstico principal se capturó con Deno
> 2.9.8 disponible; `07-diagnostics-sin-deno.png` conserva el estado con el aviso
> ámbar para equipos sin ese runtime.

<details>
<summary>Ver tema claro y trabajo completado</summary>
<p align="center">
  <img src="docs/assets/v1.1.0/after/desktop/05-light.png" alt="Interfaz de YTMusic Web 1.1.0 en tema claro" width="1100">
</p>
<p align="center">
  <img src="docs/assets/v1.1.0/after/desktop/02-completed.png" alt="Trabajo completado en YTMusic Web 1.1.0" width="1100">
</p>
</details>

## Estado del proyecto

| Área | Estado |
|---|---|
| Funcionalidad web | Implementada y validada en navegador |
| CLI heredado | Conservado sin cambios de comportamiento |
| Audio MP3/M4A/OPUS/FLAC/original | Implementado y probado |
| AVI Xvid y MP4 | Implementado, con AVI/MP4 reales verificados |
| Gestión de trabajos y cancelación | Implementada y probada |
| Suite automatizada | **131 tests** (129 ejecutados + 2 reales opcionales omitidos por defecto) |
| Pruebas reales de red | **2/2 correctas** con `YTMWEB_REAL_TESTS=1` |
| Prueba física SoundStream/USB/SD | **Pendiente**; no se declara realizada |

La validación técnica con FFprobe no garantiza compatibilidad física con un modelo
concreto de estéreo. Prueba un archivo antes de convertir una playlist completa.

## Características

### Biblioteca e interfaz

- Análisis de vídeos, playlists, canales y enlaces de YouTube Music.
- **Una sola lista** que integra selección, progreso, etapa y resultado; no hay un
  segundo listado de trabajo.
- Miniaturas, duración, disponibilidad, filtro y orden por título, artista,
  duración o estado.
- Todas las canciones disponibles seleccionadas por defecto; selección con clic,
  barra espaciadora, flechas, Todo/Nada/Invertir y visibles.
- Densidad compacta/normal, opción de seguir la canción actual y filtros por estado.
- Estados semánticos por etapa: una canción completada nunca muestra una barra roja.
- **Destino siempre visible** con unidad, espacio, FAT32, subcarpeta por playlist y
  previsualización de la ruta final.
- Perfiles rápidos, configuración avanzada plegable y control manual de parámetros.
- Barra de actividad y registro plegable con filtros, copia y exportación.
- Resumen final con archivos, tiempos por etapa, avisos agrupados y exportación.
- Diagnóstico del motor y avisos de yt-dlp/Deno agrupados y deduplicados.
- Tema oscuro por defecto, tema claro y modo según el sistema.
- Diseño responsive, skeletons, estados vacíos, notificaciones y navegación por teclado.
- Recuperación del trabajo activo al recargar el navegador.

### Audio

- MP3 CBR 320/256/192/128 kbps y VBR 0–9.
- M4A/AAC, OPUS, FLAC y audio original sin recodificar.
- ID3v2.3 + ID3v1 en MP3, carátula JPEG ≤500×500 px, proporción conservada.
- Metadatos de título, artista, álbum, año, pista, disco, género y URL de origen.
- MusicBrainz/Cover Art Archive opcional, con caché local, timeout y tolerancia a caídas.

### Vídeo

- AVI con MPEG-4 Parte 2 / etiqueta **XVID**, MP3 192 kbps y 44,1 kHz estéreo.
- Resolución máxima configurable, sin ampliar la fuente, dimensiones pares y FPS limitados.
- MP4 H.264/AAC sin recodificar cuando la fuente es compatible.
- Remultiplexado a MP4; recodificación explícita opcional si la fuente no es compatible.
- Conservar el MP4 original y/o generar un MP3 adicional desde la misma fuente.

### Motor y almacenamiento

- Un trabajador serial, estado coherente y logs incrementales por secuencia.
- Progreso global e individual con etapa, porcentaje, velocidad, ETA y tamaño.
- Cancelación segura por grupo de procesos, sin huérfanos.
- Reintento solo de canciones fallidas, reutilizando salidas ya validadas.
- Detección de montajes Linux, espacio libre y navegador de carpetas del backend.
- FAT32: aviso y bloqueo de archivos que superen 4 GiB − 1 byte.
- Nombres compatibles Windows/FAT32, ASCII opcional, organización por artista/álbum/playlist.
- Duplicados `skip`, `rename` o `replace` con confirmación explícita.
- Staging oculto, validación FFprobe, publicación atómica y `renameat2(RENAME_NOREPLACE)`.

### Seguridad

- Servidor **solo en `127.0.0.1`**.
- Token de proceso para CSRF, validación de `Host`/`Origin`/`Referer` y rechazo cross-site.
- Sin CORS ni ejecución por shell; comandos con listas de argumentos.
- Límite de 2 MiB por petición JSON, 1000 entradas por lista y timeouts de análisis.
- Rutas estáticas en lista blanca y navegador restringido a raíces locales.
- Cookies del navegador no se solicitan ni almacenan en la web. El CLI conserva
  `--cookies` y `--cookies-from-browser`.

## Requisitos

| Componente | Versión / nota |
|---|---|
| Linux | Probado en Fedora; el motor es portable a otros Linux |
| Python | **3.11 o posterior** (validado con 3.15.2) |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Actualizado; obligatorio |
| [FFmpeg](https://ffmpeg.org/) | `ffmpeg` y `ffprobe` en `PATH` |
| deno | Opcional pero recomendado; la app detecta `~/.deno/bin` y enlaza [`docs/DENO.md`](docs/DENO.md) |
| mutagen | Opcional para el CLI en OPUS/FLAC; la web no lo requiere |

No se necesitan paquetes Python adicionales ni base de datos. La persistencia es JSON.

## Inicio rápido

```bash
git clone https://github.com/DilsonZM/YTMusicWeb.git
cd YTMusicWeb

python3 ytmusic_web.py --check-deps
./ytmusic-web
```

La aplicación abre `http://127.0.0.1:8765/` en el navegador predeterminado salvo
`--no-browser`:

```bash
./ytmusic-web --port 8765
./ytmusic-web --no-browser
./ytmusic-web --debug
./ytmusic-web --help
```

Para detenerla, pulsa `Ctrl+C`. Se cancelan los trabajos activos y se termina el grupo
de procesos de `yt-dlp`/FFmpeg.

### Instalación del acceso directo

```bash
install -m 755 ytmusic-web ~/.local/bin/ytmusic-web
install -m 644 ytmusic-web.desktop ~/.local/share/applications/ytmusic-web.desktop
update-desktop-database ~/.local/share/applications 2>/dev/null || true
```

El `.desktop` usa `Exec=ytmusic-web`; el lanzador debe estar en `PATH`.

## Flujo de uso

1. Pega una URL de vídeo, playlist o canal y pulsa **Analizar**.
2. Revisa la lista; filtra o deselecciona con clic/espacio.
3. Elige un perfil o ajusta formato, metadatos, organización y destino.
4. Comprueba el espacio y pulsa **Descargar**.
5. Sigue el progreso global, por canción y el registro; cancela si es necesario.
6. Al terminar, abre la carpeta, exporta el resumen o reintenta solo las fallidas.

## Perfiles

| Perfil | Configuración |
|---|---|
| **Audio para el carro** | MP3 CBR 320 kbps, 44,1 kHz, estéreo, ID3v2.3+ID3v1, carátula ≤500 px |
| **Vídeo para el carro** | AVI Xvid + MP3 192 kbps, hasta 720p/30 FPS |
| **Máxima fidelidad** | Audio original de YouTube sin recodificar cuando sea posible |
| **Vídeo original** | MP4 H.264/AAC, copia sin recodificar si la fuente lo permite |
| **Descarga completa** | AVI + MP3 320 + MP4 original opcional |
| **Personalizado** | Control manual de todos los parámetros |

Los perfiles rellenan los controles y pueden modificarse después.

## Formatos y compatibilidad

| Salida | Notas |
|---|---|
| MP3 | Máxima compatibilidad; 320 kbps no recupera la calidad perdida de YouTube |
| M4A/AAC | Buena compatibilidad moderna; portada según contenedor |
| OPUS | 48 kHz; muchos estéreos no lo leen; carátula puede no incrustarse |
| FLAC | Sin pérdidas en codificación; no mejora una fuente con pérdidas |
| Original | Conserva el códec de YouTube; puede no ser compatible con el auto |
| AVI | Xvid + MP3; opción recomendada para vídeo en el estéreo |
| MP4 | H.264/AAC; copia sin recodificar cuando es posible |

Consulta [`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md) para límites FAT32,
resoluciones, FPS, metadatos y el procedimiento de prueba en el SoundStream.

## CLI heredado

`ytmusic.py` conserva su comportamiento y argumentos:

```bash
./ytmusic.py "https://youtu.be/VIDEO"
./ytmusic.py -o /run/media/$USER/USB/Musica --playlist "URL_DE_PLAYLIST"
./ytmusic.py --enrich "https://music.youtube.com/watch?v=..."
./ytmusic.py -b urls.txt --ascii -o /run/media/$USER/USB/Musica
./ytmusic.py --cookies-from-browser firefox "https://youtu.be/VIDEO"
./ytmusic.py --check
```

Formatos: `mp3`, `m4a`, `opus`, `flac`, `best`; mantiene `--cover`, `--enrich`,
`--folder-by-artist`, `--archive`, cookies, `--limit-rate`, `--dry-run`, `--ascii` y
el post-proceso ID3/portada.

## Arquitectura

```text
Navegador (HTML/CSS/JS vanilla)
        │  API JSON + X-YTMusic-Token
        ▼
ThreadingHTTPServer 127.0.0.1:8765
        │
        ▼
JobManager (cola serial, estados, logs con secuencia)
        │
        ▼
MediaProcessor ──► Downloader (yt-dlp)
   │               Enricher (MusicBrainz, opcional)
   │               Converter (FFmpeg)
   │               Metadata (tags, portada, nombres)
   │               Validation (FFprobe + ID3 binario)
   │               Storage (staging, FAT32, publicación atómica)
   └──────────────► Archive (historial de salidas validadas)
        │
        ▼
Disco local / USB / SD
```

Decisiones, estados, concurrencia, seguridad y flujos detallados en
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Estructura del repositorio

```text
.
├── ytmusic.py               # CLI original conservado
├── ytmusic_web.py           # entrada del servidor
├── ytmusic-web              # lanzador POSIX
├── ytmusic-web.desktop      # acceso directo GNOME/KDE
├── core/                    # servidor, jobs, pipeline y procesamiento
├── web/                     # interfaz vanilla
├── tests/                   # unittest + prueba real opcional
├── docs/                    # arquitectura, API, compatibilidad, pruebas
├── PLAN.md
├── PROGRESS.md
├── CHANGELOG.md
├── ESPECIFICACION.md
└── PROMPT_MAESTRO_YTMUSIC_WEB.md
```

## API local

La API usa JSON y un token de proceso. Endpoints principales:

| Método | Endpoint | Función |
|---|---|---|
| GET | `/api/health` | Estado y dependencias |
| GET | `/api/env` | Entorno, montajes y espacio |
| POST | `/api/inspect` | Iniciar análisis |
| GET | `/api/inspect/{id}` | Consultar análisis |
| POST | `/api/jobs` | Crear trabajo |
| GET | `/api/jobs/{id}` | Estado y log incremental |
| POST | `/api/jobs/{id}/cancel` | Cancelar |
| POST | `/api/jobs/{id}/retry` | Reintentar fallidas |
| GET/PUT | `/api/settings` | Preferencias |
| GET | `/api/profiles` | Perfiles |
| GET | `/api/storage` | Unidades y raíces |
| POST | `/api/storage/browse` | Navegar carpetas |
| POST | `/api/storage/create` | Crear subcarpeta |

Contratos, códigos de error y ejemplos completos en [`docs/API.md`](docs/API.md).

## Configuración y datos

Se respetan las variables XDG:

```text
~/.config/ytmusic-web/settings.json       # preferencias, escritura atómica 0600
~/.local/share/ytmusic-web/downloads.json # historial de salidas validadas
~/.cache/ytmusic-web/musicbrainz/         # caché opcional
~/.cache/ytmusic-web/app.log              # log operativo rotado 1 MiB × 3
```

El destino por defecto es `~/Music`. No se almacenan cookies, tokens ni credenciales.

## Pruebas

```bash
python3 -m unittest discover -s tests -v
```

Resultado local: **131 tests**, 129 ejecutados y 2 pruebas reales opcionales omitidas.

```text
Ran 131 tests in 73.3s
OK (skipped=2)
```

Pruebas reales autorizadas con Big Buck Bunny (Blender Foundation, CC BY 3.0):

```bash
YTMWEB_REAL_TESTS=1 python3 -m unittest -v tests.test_real_network
```

Resultado: **2/2 correctas**. Evidencia FFprobe, hashes, jobs reales y validación de la
interfaz en [`docs/TESTING.md`](docs/TESTING.md).

La integración continua ejecuta la suite en Python 3.11 y 3.12 con FFmpeg en Ubuntu
([workflow](.github/workflows/tests.yml)). Los tests reales de red quedan fuera de CI
para no descargar contenido automáticamente.

## Seguridad

La aplicación está diseñada para un único usuario local. No la expongas a la red
local ni a Internet. Consulta [`SECURITY.md`](SECURITY.md) para el modelo de amenazas
y cómo reportar un problema de forma privada.

## Limitaciones conocidas

- La prueba física en un SoundStream 7" y en un USB/SD FAT32 real está pendiente.
- Si Deno no está instalado, algunas calidades de YouTube pueden faltar y la app lo
  advierte. YTMusic Web detecta una instalación local en `~/.deno/bin` aunque no esté
  en el `PATH` del shell; instalación oficial y alternativas en
  [`docs/DENO.md`](docs/DENO.md). No se instala automáticamente.
- La web no gestiona cookies/edad por seguridad; el CLI sí las admite.
- OPUS con carátula puede no incrustarse según FFmpeg; se conservan las etiquetas y
  se informa de la limitación.
- La recuperación tras reiniciar el servidor queda para una versión posterior.
  Recargar el navegador sí recupera el trabajo mientras el servidor siga vivo.
- YouTube cambia con frecuencia; mantén `yt-dlp` actualizado.
- La validación técnica no equivale a compatibilidad garantizada con el hardware.

## Documentación

| Documento | Contenido |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Componentes, flujos, estados, concurrencia y decisiones |
| [docs/API.md](docs/API.md) | Contratos REST, autenticación, ejemplos y errores |
| [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) | MP3, AVI, MP4, FAT32 y SoundStream |
| [docs/DENO.md](docs/DENO.md) | Runtime JavaScript de yt-dlp: Deno, Node, QuickJS y Bun |
| [docs/TESTING.md](docs/TESTING.md) | Pruebas, evidencia FFprobe, UI y pendientes físicos |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Próximos pasos y alcance futuro |
| [PLAN.md](PLAN.md) | Plan de fases y criterios de aceptación |
| [PROGRESS.md](PROGRESS.md) | Estado del desarrollo, pruebas y decisiones |
| [CHANGELOG.md](CHANGELOG.md) | Cambios relevantes por versión |
| [SECURITY.md](SECURITY.md) | Modelo de amenazas y reporte responsable |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Guía de contribución y pruebas |

## Créditos

- Big Buck Bunny, © Blender Foundation, **CC BY 3.0**, usado para pruebas técnicas y
  capturas.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) y [FFmpeg](https://ffmpeg.org/) por el
  motor de descarga y procesamiento.
- Interfaz construida con HTML5, CSS3 y JavaScript vanilla, sin frameworks ni CDN.

## Licencia

Este repositorio no incluye todavía un archivo `LICENSE`; el autor no concede una
licencia de reutilización en esta versión. El contenido multimedia de prueba conserva
sus propias licencias. Si necesitas reutilizar el código, contacta con el autor.
