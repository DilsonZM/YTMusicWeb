# Arquitectura de YTMusic Web

[← Volver al README](../README.md) · [Índice de documentación](README.md)

---

## 1. Visión general

YTMusic Web es una aplicación local de un solo usuario. Un servidor HTTP embebido
atiende la interfaz y una API JSON; un único hilo trabajador ejecuta una canción a la
vez para no saturar CPU, disco o red. La fuente de verdad del estado es el backend.

```text
Navegador (HTML/CSS/JS vanilla)
        ↓ fetch JSON + X-YTMusic-Token
ThreadingHTTPServer 127.0.0.1:8765
        ↓
Application (rutas, seguridad, almacenamiento)
        ↓
JobManager (cola serial, estados, logs con secuencia)
        ↓
MediaProcessor (pipeline por canción)
   ├── Downloader  → yt-dlp (proceso en sesión propia)
   ├── Enricher    → MusicBrainz / Cover Art Archive (opcional)
   ├── Converter   → FFmpeg (progreso por pipe:1)
   ├── Metadata    → limpieza, etiquetas, carátula, nombres
   ├── Validation  → FFprobe + comprobaciones binarias ID3
   ├── Storage     → staging, espacio, FAT32, publicación atómica
   └── Archive     → historial de salidas validadas
        ↓
Disco local / USB / SD
```

## 2. Archivos y responsabilidades

| Archivo | Responsabilidad |
|---|---|
| `ytmusic.py` | CLI original y motor de metadatos/post-proceso reutilizable. Sin efectos al importar. |
| `ytmusic_web.py` | Punto de entrada delgado; ajusta `sys.path` y llama a `core.server.main`. |
| `ytmusic-web` | Lanzador POSIX que resuelve su propio directorio, sin rutas absolutas. |
| `ytmusic-web.desktop` | Acceso directo GNOME/KDE con `Exec=ytmusic-web`. |
| `core/server.py` | `ThreadingHTTPServer`, API REST/JSON, seguridad, estáticos, CLI de arranque. |
| `core/jobs.py` | Estados, cola serial, un trabajador, snapshots, logs incrementales, retry, cancelación. |
| `core/pipeline.py` | Orquestación por canción: descarga, enriquecimiento, conversión, etiquetado, validación, staging y publicación. |
| `core/inspector.py` | Validación de URLs, análisis asíncrono con yt-dlp, normalización de listas, cancelación. |
| `core/downloader.py` | Comandos yt-dlp seguros, selector de formato, progreso estructurado, reintentos transitorios. |
| `core/converter.py` | FFprobe, escalado sin ampliación, AVI/MP4, audio, progreso FFmpeg. |
| `core/metadata.py` | Limpieza conservadora de títulos, etiquetas, carátula, MusicBrainz con caché, nombres. |
| `core/validation.py` | Validación técnica real de MP3/M4A/OPUS/FLAC/AVI/MP4. |
| `core/storage.py` | Montajes Linux, espacio, FAT32, navegación, creación, staging y publicación atómica. |
| `core/archive.py` | Registro persistente de salidas validadas y firmas de duplicados. |
| `core/settings.py` | Preferencias XDG, validación estricta, escritura atómica. |
| `core/profiles.py` | Definición y normalización de perfiles rápidos. |
| `core/process_runner.py` | Subprocesos sin shell, lectura no bloqueante, timeout, cancelación por grupo. |
| `web/index.html` | Estructura semántica, plantillas y símbolos SVG. |
| `web/app.css` | Diseño responsive, temas, estados, animaciones discretas. |
| `web/app.js` | Estado de UI, análisis, selección, configuración, polling, logs, diálogos. |

Se añadieron `core/pipeline.py` y `core/server.py` respecto al árbol orientativo del
prompt maestro para evitar un servidor monolítico. No cambia ningún contrato público.

### 2.1 Interfaz 1.1.0

La UI mantiene una sola colección de canciones (`state.items`) y superpone el estado
del trabajo (`jobItem`) y del trabajo anterior en recuperaciones/reintentos. No existe
un segundo listado completo: la playlist, la selección, el progreso y el resultado se
pintan en la misma fila. Cada fila lleva `data-key`; `client_key` une la fila con el
elemento del trabajo aunque se repita un `video_id`.

El shell usa `100dvh` en escritorio: cabecera, barra de URL, workspace con playlist y
configuración, destino fijo y pie de descarga. En pantallas estrechas pasa a una
columna con scroll de documento. El destino, el espacio y la ruta final permanecen
visibles; la configuración avanzada vive en un `<details>` y el registro en un panel
plegable.

Los estados de fila son semánticos y se derivan del estado del backend, nunca del
texto del log. Los avisos genéricos de yt-dlp (runtime JavaScript/Deno, formatos)
se canonizan y deduplican en la cabecera y en el resumen; el detalle técnico completo
queda en el registro. La barra de actividad inferior solo se muestra mientras el
trabajo está activo; al terminar, el resultado pasa a la franja de la playlist.

El backend expone `client_key`, `timings` por etapa y `diagnostics` (Python,
plataforma, dependencias, rutas y runtimes JavaScript). El frontend usa esos datos
para la recuperación, el resumen y el diálogo de diagnóstico. Al arrancar,
`core.server` añade `~/.deno/bin` al `PATH` del propio proceso si existe el
binario, para que la detección y los subprocesos de yt-dlp no dependan del perfil
del shell; no modifica el sistema ni instala nada.

## 3. Flujo de una canción

1. **Crear trabajo:** el servidor valida elementos, URLs, perfil, configuración,
   destino, espacio estimado y FAT32. Encola el `job_id`.
2. **Pre-chequeo de duplicados:** solo con política `skip`, busca en el archivo una
   salida validada de la misma firma, formato y destino. Si el archivo ya no existe,
   no bloquea.
3. **Staging:** crea `destino/.ytmusic-web-tmp/<job>/<item>/`, oculto y en el mismo
   filesystem que el destino, para que la publicación final sea atómica.
4. **Descarga:** yt-dlp descarga la fuente a un nombre fijo, escribe `.info.json` y
   una miniatura si se necesita carátula. No se usa `--download-archive` del CLI.
5. **Metadatos:** se derivan título/artista del info y del canal con heurísticas
   conservadoras; se limpian reclamos promocionales; se conserva Live/Remix/
   Remastered. MusicBrainz opcional completa solo campos ausentes.
6. **Conversión:** audio con FFmpeg y parámetros del perfil; video AVI o MP4 según
   configuración. El MP4 se copia/remuxa si es H.264/AAC; si no, falla claramente
   salvo autorización explícita de recodificado.
7. **Etiquetado y carátula:** se reescribe el audio sin recodificar para incorporar
   *tags* y JPEG. Si un contenedor no admite portada, se reintenta sin ella y se
   informa la limitación. MP3 usa ID3v2.3 + ID3v1.
8. **Validación:** FFprobe comprueba códec, bitrate, frecuencia, canales, duración,
   resolución, FPS, *pixel format*, etiqueta XVID, metadatos y carátula; se leen
   cabeceras ID3 binarias. Un fallo no publica el archivo.
9. **Publicación:** se comprueba tamaño/FAT32/espacio, se renombra atómicamente y se
   hace `fsync`; después se registra en el historial. El staging se elimina al
   completar. Si falla la conversión, se conserva la fuente temporal para diagnóstico.
10. **Resumen:** salidas validadas, tamaño, errores, omitidas, canceladas y rutas.

## 4. Estados

Trabajo:

```text
queued → running → completed
                 → completed_with_errors
                 → cancelled
                 → failed
        running → cancelling → cancelled
        queued  → cancelled
```

Canción:

```text
pending → inspecting → downloading → converting → enriching
        → tagging → validating → saving → completed
        → skipped | failed | cancelled
```

Las transiciones viven en `core/jobs.py`. La UI no infiere estados desde el texto de
los logs. Los logs tienen `seq` monotónica y el cliente pide solo lo nuevo con
`cursor`; si el buffer se recortó, `truncated=true`.

## 5. Concurrencia

- `ThreadingHTTPServer` atiende peticiones concurrentes.
- Un único hilo `ytmw-worker` procesa trabajos en serie; un trabajo a la vez.
- Cada proceso se inicia con `start_new_session=True`; la cancelación envía SIGTERM
  al grupo y, tras una espera limitada, SIGKILL. La API HTTP sigue disponible.
- Los callbacks de progreso se ejecutan fuera del hilo HTTP y actualizan estructuras
  protegidas por `RLock`.
- Los polls del frontend usan `AbortController`, intervalos adaptativos y no se
  superponen; al ocultar la pestaña bajan de frecuencia.
- Cerrar la pestaña no cancela. Recargar recupera el trabajo activo y el último
  resumen mientras el servidor siga vivo. La recuperación tras reinicio del servidor
  queda fuera de esta versión.

## 6. Almacenamiento y publicación

- `core/storage.py` lee `/proc/self/mounts` y calcula uso con `shutil.disk_usage`.
  No asume que toda carpeta de `/mnt` sea extraíble.
- El navegador de carpetas solo expone raíces permitidas y resuelve enlaces para
  evitar traversal.
- Los archivos se escriben en el staging del destino y se publican con `os.replace`.
  Si el staging estuviera en otro filesystem, `publish_atomic` copia a un `.part` en
  destino, fsync y renombra; nunca escribe el nombre definitivo a medias.
- La política de duplicados es `skip`, `rename` o `replace`; `replace` requiere
  `confirm_replace: true` en la creación del trabajo y confirmación en la UI.
- El registro de descargas guarda ID de origen, tipo de salida, firma de parámetros,
  destino, ruta, tamaño, validación y fecha. Un registro cuyo archivo desapareció no
  bloquea una nueva descarga.

## 7. Seguridad

- Bind exclusivo a `127.0.0.1`; `Host` debe ser `127.0.0.1`/`localhost` con el puerto
  real.
- Token de proceso inyectado en el HTML; todas las APIs salvo `GET /api/health`
  exigen `X-YTMusic-Token` con comparación en tiempo constante.
- `Origin` y `Referer`, si existen, deben ser del mismo origen. Se rechaza
  `Sec-Fetch-Site: cross-site`. Sin CORS ni `OPTIONS` permisivo.
- Cuerpo JSON máximo 2 MiB, tipo `application/json`, Content-Length obligatorio.
- URLs de YouTube con host, esquema, puerto y forma validados; los elementos del
  trabajo se reconstruyen desde IDs válidos, no se confía en URLs arbitrarias.
- Todas las órdenes externas usan listas de argumentos y `shell=False`. Los títulos y
  metadatos externos se escapan en el frontend con `textContent`.
- CSP, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `nosniff` y
  `Permissions-Policy` restrictiva.
- Firewall de dependencia: si falta yt-dlp/FFmpeg/FFprobe la UI lo indica y no permite
  descargar.

## 8. Decisiones relevantes

1. **Inspección asíncrona** con `GET /api/inspect/{id}` y soporte `wait:true` para
   compatibilidad con la especificación original.
2. **Calidades MP3**: superconjunto de 320/256/192/128 y VBR 0–9. VBR 10 se rechaza
   porque libmp3lame no lo admite; documentado como discrepancia.
3. **Carátula** ≤500 px por lado, proporción conservada y sin ampliación.
4. **Escalado AVI/MP4** calculado en Python; nunca amplía, mantiene proporción y
   dimensiones pares.
5. **Repositorio:** 1.0.0 está publicado con tag `v1.0.0`; los cambios de 1.1.0
   permanecen en el árbol de trabajo y no se publican ni etiquetan sin autorización.
6. **Cookies web** no expuestas por seguridad; el CLI conserva sus opciones.
7. **OPUS y carátula** se intentan con FFmpeg; si el contenedor no lo permite se
   informa y se conservan las etiquetas. No se declara una carátula que no existe.
8. **Logs de trabajo en memoria**, limitados a 4000 entradas por trabajo y exportables.
   El registro persistente de archivos sí es en disco (`downloads.json`). El log
   operativo del servidor se escribe en `~/.cache/ytmusic-web/app.log` con rotación
   de 1 MiB y 3 copias.
9. **Un solo trabajador** para mantener CPU/IO y orden predecible; la API sigue
   disponible y la cola permite varios trabajos.

## 9. Limitaciones conocidas

- YouTube cambia; se recomienda actualizar `yt-dlp`.
- Si `deno` falta, algunas calidades pueden faltar; la app lo detecta, lo advierte y
  busca una instalación local en `~/.deno/bin` antes de ejecutar yt-dlp. La
  instalación oficial y las alternativas están en [`DENO.md`](DENO.md).
- La validación técnica no garantiza compatibilidad física con un SoundStream concreto.
- No hay USB/SD físico conectado en el entorno de pruebas; FAT32 se prueba con mocks y
  límites, no con hardware.
- La reproducción dentro de la app no forma parte del alcance.
- La recuperación de trabajos tras reiniciar el servidor queda para una versión futura.
