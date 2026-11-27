# Progreso — YTMusic Web

Actualizado: 2026-11-27.

## Estado general

| Fase | Estado | Cierre |
|---|---|---|
| 0 — Auditoría y fundamentos | completada | CLI auditado y conservado; plan, entorno y contradicciones documentados |
| 1 — Infraestructura/API | completada | servidor, seguridad, contratos, jobs y ejecución de procesos probados |
| 2 — Interfaz e inspección | completada | análisis real, lista, selección, filtros, perfiles y navegador de carpetas validados |
| 3 — Audio | completada | MP3 320 real con ID3v2.3+ID3v1 y carátula; M4A/OPUS/FLAC/original probados |
| 4 — Video | completada | AVI Xvid real 426×240 + MP3; MP4 copy real; transcode sintético validado |
| 5 — Gestor avanzado | completada | progreso, cancelación, reintentos, logs, resumen y recuperación al recargar |
| 6 — Almacenamiento/Linux | completada | montajes, navegador, creación, espacio, FAT32, duplicados y lanzadores |
| 7 — Estabilización/entrega | completada | 127 tests, pruebas reales, UI headless, documentación y revisión de seguridad |
| 8 — Rediseño UX/UI 1.1.0 | completada | lista única, densidad, destino fijo, actividad, diagnóstico, tiempos y capturas |

La única validación no realizada es la **prueba física** en un estéreo SoundStream real
y en USB/SD real; se documenta como pendiente y no se declara como éxito.

## Fase 0 — Auditoría

- Leídos íntegramente `ESPECIFICACION.md` y `PROMPT_MAESTRO_YTMUSIC_WEB.md`.
- Auditado `ytmusic.py`: CLI, MP3 320, ID3, carátula, MusicBrainz, archivo, cookies y
  post-proceso.
- Comprobado el entorno: Python 3.15.2, yt-dlp 2026.10.26, FFmpeg 9.0.2, sin
  mutagen/deno; `node` presente pero el solver de YouTube falla.
- Detectadas y documentadas las contradicciones en `PLAN.md`:
  inspección síncrona/asíncrona, calidades VBR, carátula 500×500 vs. no ampliar,
  escalado AVI 720p vs. no ampliar, cookies web, módulos adicionales.
- Creados `.gitignore`, `PLAN.md`, `PROGRESS.md`.

## Fase 1 — Infraestructura y API

Implementado:

- `core/process_runner.py` con subprocesos en sesión propia, lectura dual,
  timeout, cancelación por `killpg` y registro para apagado.
- `core/settings.py` (XDG, validación, JSON atómico, recuperación de archivo
  inválido), `core/profiles.py`, `core/archive.py`, `core/storage.py` base.
- `core/jobs.py`: cola serial, estados, logs con secuencia, cancelación, retry,
  snapshots y resumen.
- `core/server.py`: ThreadingHTTPServer, token, Host/Origin/Referer, CSP, límites,
  estáticos en lista blanca y contratos de error.
- `ytmusic_web.py`, `ytmusic-web`, `.desktop`.

Pruebas: `test_api`, `test_jobs`, `test_settings`, `test_archive`, `test_storage`,
`test_process_runner`. Corregido el consumo de cuerpos en cancel/retry (evitaba un
error 501 en la siguiente petición keep-alive).

## Fase 2 — Interfaz e inspección

- `core/inspector.py` asíncrono con validación estricta de URL, límites, timeout,
  cancelación, normalización y detección de privados/eliminados.
- UI completa: tema oscuro/claro/sistema, layout responsive, skeletons, toasts,
  modales, perfiles, teclado, filtro, selección, estimación, navegador de carpetas.
- Validado con Chrome headless/CDP: análisis real de Big Buck Bunny, selección
  por clic y espacio (1→0→1), filtro sin alterar selección, Todo/Nada/Invertir,
  perfiles, tema y creación/selección de carpeta.
- Corregidos: `[hidden]` anulado por CSS, perfil rápido no renderizado, doble `≈`,
  gramática, perfil marcado como personalizado al cambiar solo el destino,
  etiquetas duplicadas de unidades y pista de audio con títulos con guion.

## Fase 3 — Audio

- Descarga y progreso estructurado; MP3 CBR/VBR, M4A, OPUS, FLAC y original.
- Limpieza conservadora de títulos; separación artista/título con heurística;
  MusicBrainz opcional con caché, cancelación y tolerancia a caídas.
- Carátula ≤500 px sin ampliar; MP3 ID3v2.3+ID3v1; metadatos completos.
- Validación FFprobe + cabeceras binarias.
- Evidencia real: MP3 320 kbps, 44.1 kHz, 2 canales, 25.410.279 B, carátula
  500×281, ID3v2.3 + ID3v1; job completado en 22 s.
- MusicBrainz real: álbum Despacito, año 2017, género Latin, portada 79.173 B.

## Fase 4 — Video

- AVI Xvid + MP3 192, 720p máximo por perfil, sin ampliar, dimensiones pares,
  FPS limitados; metadatos RIFF.
- MP4 copy/remux H.264/AAC sin recodificar; fallback explícito a transcodificación;
  MP4 original opcional en AVI.
- Reutilización de una sola fuente para AVI + MP3 + MP4; temporales, validación y
  publicación.
- Evidencia real: AVI 426×240, MPEG-4/`XVID`, `yuv420p`, MP3 192 kbps/44.1/2,
  metadatos, 58.756.388 B. MP4 copia 426×240 H.264/AAC. MP3 adicional 320 kbps.
- Test sintético de FPS 60→24 y transcode MP4 a H.264/AAC.

## Fase 5 — Gestor avanzado

- Estados de trabajo y canción, cola serial, progreso global/individual, ETA,
  velocidad, logs incrementales y resumen.
- Cancelación por grupo de procesos; sin huérfanos comprobados.
- Recuperación al recargar el navegador mientras el servidor sigue vivo.
- Reintento solo de fallidas; se reutilizan salidas ya validadas.
- Corregido progreso no monótono al pasar de conversión a etiquetado/validación,
  velocidad de FFmpeg mostrada como velocidad de descarga y duplicación de
  “Transcurrido”.
- Prueba de la UI: recarga con trabajo activo al 62%, cancelación con confirmación,
  resumen `1 cancelada` y ningún proceso yt-dlp/FFmpeg remanente.

## Fase 6 — Almacenamiento y Linux

- Detección de montajes Linux, filesystem, espacio, permisos y extraíbles.
- Navegador de carpetas del backend, creación de subcarpetas, recordar destino.
- Nombres FAT32/Windows, ASCII, organización por artista/álbum/playlist,
  duplicados skip/rename/replace con confirmación y publicación atómica.
- `renameat2(RENAME_NOREPLACE)` con fallback; staging oculto y fsync.
- Comprobación de FAT32 (4 GiB−1), espacio estimado y real.
- Lanzador `ytmusic-web`, entrada `.desktop`, detección de instancia existente,
  apertura de navegador y apagado con SIGINT/SIGTERM/SIGHUP.
- No hay USB/SD físico; pruebas con `/tmp`, mocks de FAT32 y límites.

## Fase 7 — Estabilización y entrega

- Suite final: **127 tests, 125 ejecutados, 2 opcionales de red omitidos** en la
  ejecución normal; la prueba real opcional pasa 2/2 con `YTMWEB_REAL_TESTS=1`.
- Pruebas reales: inspección, job de audio, job de video con tres salidas, MP3/AVI/
  MP4 verificados con FFprobe, ID3 binario y hashes.
- Pruebas de seguridad: token, Host/Origin, traversal, límites, keep-alive.
- Documentación: README, ARCHITECTURE, API, COMPATIBILITY, TESTING, CHANGELOG.
- Capturas en `docs/assets/` y evidencia detallada en `docs/TESTING.md`.
- Repositorio publicado en <https://github.com/DilsonZM/YTMusicWeb>, rama `main`,
  con guía de contribución, política de seguridad, roadmap e integración continua.

## Fase 8 — Rediseño UX/UI 1.1.0

- Shell compacto con cabecera, barra de URL, workspace, destino fijo y pie de
  descarga; sin dependencias nuevas.
- Se unificó la playlist y el trabajo en una sola lista: cada canción conserva
  selección, estado, progreso y resultado. Se eliminó el segundo listado completo.
- Estados semánticos por etapa; completadas en verde, avisos en ámbar y errores en
  rojo. Se eliminaron las barras rojas sobre canciones completadas.
- Avisos de yt-dlp/Deno agrupados y deduplicados; el aviso genérico se traduce a un
  mensaje único y el detalle técnico queda en el registro.
- Tarjeta de destino con unidad, espacio, FAT32, subcarpeta por playlist y ruta
  final; botón de descarga siempre visible en 1366×768.
- Configuración avanzada plegable, perfiles, filtros, orden, densidad, seguimiento
  de la canción actual y bloqueo de selección durante el trabajo.
- Barra de actividad, registro plegable con filtros/copia/exportación, resumen final
  con archivos, tiempos por etapa y advertencias.
- Diagnóstico del motor con Python, plataforma, dependencias, rutas, límites y
  runtimes JavaScript; documento `docs/DENO.md`.
- Deno 2.9.8 instalado localmente en `~/.deno/bin`; la app añade esa ruta a su
  propio `PATH` al arrancar, aunque el shell no la tenga. yt-dlp actualizado a
  2026.11.23 para corregir la resolución de retos con el player actual.
- Backend: `client_key` conservado de la API al trabajo y al reintento; tiempos por
  etapa agregados en `summary.timings`; diagnóstico con detección de Node/Bun/QuickJS;
  eliminación de llamadas duplicadas a FFprobe en conversión.
- Pruebas de UI/CDP: 53 canciones reales, 1366×768, 1280×600, 1920×1080, 820×1180 y
  390×844; listas sintéticas de 100/500/1000 filas; trabajo real, cancelación,
  error, reintento, recarga, resumen, registro, diagnóstico y tema claro.
- Rendimiento medido: 100 filas ≈0,26 s; 500 filas ≈0,53 s; 1000 filas ≈1,15 s de
  render. El máximo funcional es 500; no se requiere virtualización en ese límite.
- Suite ampliada a **131 tests** con `client_key`, tiempos por etapa, detección de rutas de Deno y estructura del diagnóstico.

## Decisiones y problemas corregidos

1. Se mantuvo `ytmusic.py` intacto; la web usa el proyecto como raíz y reutiliza su
   motor de metadata/MusicBrainz.
2. Inspección asíncrona con `wait:true` compatible.
3. VBR 10 se rechaza; se acepta 0–9 (límite real de libmp3lame).
4. La carátula no fuerza 500×500: limita el lado mayor sin ampliar.
5. OPUS no admite carátula con este FFmpeg; se conserva audio/etiquetas y se avisa.
6. La web no gestiona cookies por seguridad; el CLI sí.
7. Se corrigió el nombre automático en títulos con guion cuando el canal no
   corresponde al prefijo (`Big Buck Bunny - Official...`).
8. Se corrigió la regresión de progreso y la velocidad de conversión.
9. Se corrigió el consumo de cuerpo en endpoints de cancelación (keep-alive).
10. Se creó el repositorio Git local y se publicó en
    <https://github.com/DilsonZM/YTMusicWeb>, con autorización explícita del usuario.
    No se publicó contenido multimedia descargado.
11. Deno se instaló localmente en `~/.deno/bin`; la app añade esa ruta a su propio
    `PATH` al arrancar. Se actualizó yt-dlp a 2026.11.23 porque el player actual
    exigía una versión más reciente para resolver los retos con EJS.

## Pendiente / próximos pasos

- Probar físicamente MP3 y AVI en el SoundStream 7".
- Probar USB/SD FAT32 real, desconexión y 4 GiB.
- Mantener yt-dlp y Deno actualizados; el diagnóstico recuerda comprobarlo.
- Recuperación de trabajos tras reinicio del servidor.
- Integración opcional de mutagen para carátula OPUS/FLAC en la web.
