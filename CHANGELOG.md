# Changelog

## [1.1.0] — 2026-11-27

Rediseño de experiencia, densidad y descarga sobre el motor y el CLI de 1.0.0. No se
reescribió el pipeline ni se añadieron frameworks, CDN ni dependencias Python.

### Corregido

- **Lista duplicada:** la playlist y el trabajo comparten ahora una sola lista de
  canciones; desaparece el segundo listado completo de resultados.
- **Avisos Deno repetidos:** los mensajes genéricos de yt-dlp se agrupan y
  deduplican en un único aviso comprensible, tanto durante la descarga como en el
  resumen.
- **Barras rojas sobre canciones completadas:** el color de cada fila y de su barra
  es ahora semántico (azul para descarga, violeta para conversión, verde para
  completada, ámbar para aviso, rojo solo para error). Una canción completada no
  muestra rojo.
- **Configuración y destino cortados:** destino, espacio, ruta final y botón de
  descarga permanecen visibles en 1366×768; la configuración avanzada se pliega y
  el panel se desplaza sin romper el layout.
- **Recuperación tras recargar:** el destino, el perfil y los tiempos del trabajo
  recuperado se sincronizan con la configuración mostrada.
- **Resumen:** los avisos ya no se duplican y el diálogo cabe en pantallas
  compactas.

### Añadido

- Shell de aplicación con cabecera compacta, barra de URL, workspace y pie fijo.
- Lista unificada con selección, progreso, etapa, velocidad, tamaño y resultado
  final en la misma fila.
- Modos de densidad compacta y normal, filtro por estado, orden por título,
  artista, duración o estado y opción de seguir la canción actual.
- Tarjeta de destino siempre visible con unidad, espacio libre, aviso FAT32,
  subcarpeta por playlist y previsualización de la ruta final.
- Barra de actividad inferior y registro plegable con filtros, autoscroll, copia y
  exportación.
- Resumen final con archivos, tamaños, tiempos por etapa, advertencias agrupadas y
  exportación JSON.
- Diálogo de diagnóstico del motor con versiones, Python, plataforma, rutas,
  límites y estado de los runtimes JavaScript.
- Detección automática de Deno en `~/.deno/bin`, aunque el lanzador no herede esa
  ruta del `PATH` del shell.
- `client_key` en la API y en los trabajos para conservar la correspondencia exacta
  entre canciones aunque se repita un `video_id`.
- Tiempos por etapa por canción y agregados por trabajo (`summary.timings`).
- Documento [`docs/DENO.md`](docs/DENO.md) con la instalación oficial y las
  alternativas de runtime JavaScript de yt-dlp.

### Conservado

- Motor de descarga, conversión, metadatos, validación, staging y publicación.
- CLI `ytmusic.py`, argumentos y comportamiento.
- API, token, Host/Origin, límites, CSP y navegador de carpetas restringido.
- Perfiles, formatos, FAT32, duplicados, cancelación y reintento de fallidas.

### Limitaciones conocidas

- La prueba física en SoundStream/USB/SD FAT32 sigue pendiente.
- Deno no se instala automáticamente; sin él algunas calidades de YouTube pueden
  faltar y la interfaz lo advierte.
- La recuperación tras reiniciar el servidor sigue fuera de alcance; recargar el
  navegador sí recupera el trabajo mientras el servidor viva.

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
