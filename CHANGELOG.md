# Changelog

## [1.0.0] — 2026-11-27

Primera versión completa de YTMusic Web, manteniendo el CLI existente.

### Documentación y repositorio

- README profesional con capturas, badges, arquitectura, estado del proyecto y
  guía de inicio rápido.
- Índice de documentación, política de seguridad, guía de contribución y roadmap.
- Integración continua para ejecutar la suite en Python 3.11 y 3.12 con FFmpeg.
- Publicación del repositorio en GitHub: <https://github.com/DilsonZM/YTMusicWeb>.

### Añadido

- Servidor HTTP local en `127.0.0.1` con API REST/JSON, token de sesión y
  validación de Host/Origin, CSP y límites de petición.
- Interfaz web responsive en HTML/CSS/JS vanilla: tema oscuro/claro/sistema,
  skeletons, estados vacíos, notificaciones, perfiles rápidos y navegación por
  teclado.
- Inspección asíncrona de videos, playlists, canales y YouTube Music con
  cancelación, límites y timeout.
- Gestor de trabajos serial, logs incrementales, estados por canción, progreso
  global/individual, ETA, cancelación por grupos de procesos y reintento de fallidas.
- Audio MP3 CBR/VBR, M4A/AAC, OPUS, FLAC y original; etiquetas ID3v2.3 + ID3v1,
  carátula JPEG ≤500 px y metadatos.
- Enriquecimiento opcional con MusicBrainz/Cover Art Archive, caché local y
  tolerancia a indisponibilidad.
- Video AVI Xvid + MP3 sin ampliación de resolución, límite de FPS, MP4 sin
  recodificar/remultiplexado y recodificación explícita opcional.
- Validación con FFprobe y lectura binaria de ID3 antes de publicar.
- Organización plana/artista/álbum/playlist, ASCII, nombres FAT32, staging y
  publicación atómica, control de duplicados y FAT32 4 GiB.
- Detección de montajes Linux, espacio, navegador de carpetas, creación de
  subcarpetas y apertura con `xdg-open`.
- Lanzadores `ytmusic_web.py`, `ytmusic-web` y `ytmusic-web.desktop`.
- Suite `unittest` sin dependencias y prueba real opcional.
- Documentación de arquitectura, API, compatibilidad, pruebas y uso.

### Conservado

- `ytmusic.py` con su CLI, argumentos, valores por defecto, comportamiento,
  cookies, archivo de descargas, MusicBrainz y post-proceso.
- Formato por defecto MP3 320/44,1 kHz/estéreo, ID3v2.3+ID3v1 y carátula.

### Limitaciones conocidas

- No se ha probado físicamente con un estéreo SoundStream ni con un USB/SD real.
- La web no gestiona cookies de navegador por seguridad; el CLI sí.
- OPUS con carátula depende de las capacidades de FFmpeg y puede no incrustarla;
  se informa de forma explícita.
- La recuperación de trabajos tras reiniciar el servidor queda para una versión
  posterior. Recargar el navegador sí recupera el trabajo mientras el servidor viva.
- `deno` no está instalado en el entorno de validación; algunas calidades de YouTube
  pueden faltar y se avisa.
