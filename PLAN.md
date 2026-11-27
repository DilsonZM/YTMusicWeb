# Plan de desarrollo — YTMusic Web

## 1. Resumen de la auditoría inicial

Fecha: 2026-11-27.

Repositorio revisado: solo contenía `ESPECIFICACION.md`, `PROMPT_MAESTRO_YTMUSIC_WEB.md` y
`ytmusic.py` (774 líneas, ejecutable). No había repositorio Git inicializado ni otros archivos.
No se han eliminado ni reescrito funcionalidades existentes.

Estado real comprobado:

- Python 3.15.2.
- `yt-dlp` 2026.10.26 en `~/.local/bin/yt-dlp`.
- FFmpeg/FFprobe 9.0.2.
- `mutagen` no instalado; se mantendrá como opcional.
- `deno` no instalado. `node` existe, pero el resolver de retos de YouTube falla con la versión
  actual de yt-dlp; la descarga de audio/vídeo de YouTube funciona con formatos limitados.
  Se documentará como limitación del entorno y se recomendará deno, sin instalarlo.
- `xdg-open` disponible.
- No hay unidad extraíble real montada (`/mnt/usb` pertenece al filesystem raíz); las pruebas de
  USB/FAT32 se harán con directorios temporales y mocks. Queda pendiente la validación física.

`ytmusic.py` ya implementa: descarga de audio, MP3 320/44.1 kHz/estéreo, ID3v2.3 + ID3v1,
carátula JPEG ≤500 px, limpieza de títulos, MusicBrainz/Cover Art Archive opcional, archivo de
descargas, plantilla de nombres, cookies, ASCII, batch, dry-run, check y post-proceso interno.
Se conservará intacto su comportamiento y se reutilizarán `metadata_args`, `probe`, `make_cover`,
`embed`, `mb_lookup`, `postprocess` y utilidades de normalización.

## 2. Contradicciones y decisiones documentadas

1. **Inspección síncrona vs. asíncrona.** La especificación describe `POST /api/inspect` devolviendo
   las entradas; el prompt maestro permite devolver un ID para análisis asíncrono. Se implementa el
   flujo asíncrono con `GET /api/inspect/{id}` (mejor UX y cancelación). Se admite además
   `POST /api/inspect` con `"wait": true` para obtener el resultado final (compatibilidad).
2. **Calidades MP3.** La especificación pide 320/256/VBR 0–10; el prompt maestro añade 192/128 y
   VBR 0–9. Se aceptan 320k, 256k, 192k, 128k y `vbr-0` … `vbr-9`; `vbr-10` se rechaza con mensaje
   claro. Es un superconjunto compatible con ambos documentos.
3. **Carátula.** La especificación habla de 500×500; el prompt maestro exige conservar proporciones
   y no ampliar imágenes. Se limita el lado mayor a 500 px sin recortar ni ampliar.
4. **Escalado AVI.** La especificación limita a 1280×720; el prompt maestro prohíbe aumentar la
   resolución de origen. Se calcula el tamaño de salida en Python: máximo indicado, proporción
   conservada, dimensiones pares y nunca superior a la fuente.
5. **Arquitectura.** Se conserva `ytmusic_web.py` como punto de entrada y se añade `core/` para
   separar responsabilidades. Se agregan `core/pipeline.py` (orquestación multimedia) y
   `core/server.py` (HTTP/API) para evitar un archivo monolítico; no altera contratos públicos.
6. **Cookies del navegador.** El CLI conserva `--cookies` y `--cookies-from-browser`. La interfaz web
   no solicitará ni almacenará cookies/credenciales en esta versión por seguridad; se documenta como
   limitación y se puede usar el CLI para contenido que las requiera.
7. **Formatos sin carátula.** No se asumirá ID3 en OPUS/FLAC/M4A. Se intentará incrustación real con
   FFmpeg y se validará el resultado; si no es posible se informará como limitación, sin marcar la
   carátula como exitosa. `mutagen` sigue siendo opcional.
8. **API adicional.** Se añade `POST /api/storage/open` (abrir carpeta con `xdg-open`) y
   `GET /api/jobs?active=1` para recuperar el trabajo en curso tras recargar. Se documentan.
9. **Límites.** Máximo 1000 entradas por análisis/trabajo, cuerpo JSON 2 MiB, log en memoria 4000
   líneas por trabajo, inspecciones retenidas 1 hora. Valores elegidos por estabilidad; configurables
   donde tiene sentido.
10. **Repositorio Git.** Al inicio no existía `.git`. Con autorización explícita del
    usuario se creó un repositorio local y se publicó en
    <https://github.com/DilsonZM/YTMusicWeb> (rama `main`, tag `v1.0.0`). No se
    modificó ningún repositorio ajeno ni se publicó contenido multimedia de terceros.

## 3. Arquitectura objetivo

```text
Navegador -> HTTP 127.0.0.1:8765 (token + Host/Origin) -> core.server
                                             -> core.jobs (cola serial, un trabajador)
                                             -> core.pipeline
                                                -> core.downloader (yt-dlp)
                                                -> core.metadata (títulos, MB, carátula)
                                                -> core.converter (ffmpeg, progreso)
                                                -> core.validation (ffprobe + bins)
                                                -> core.storage (destino, staging, FAT32)
                                                -> core.archive (duplicados, historial)
```

El estado es siempre del backend. El frontend hace polling adaptativo, actualiza filas de forma
incremental y usa `textContent` para datos externos. No hay dependencias Python adicionales.

## 4. Fases, tareas y criterios de cierre

### Fase 0 — Auditoría y fundamentos

- Leer documentos, auditar CLI y entorno, detectar contradicciones.
- Crear `PLAN.md`, `PROGRESS.md`, `.gitignore`.
- Definir módulos y pruebas de regresión del CLI.
- **Cierre:** CLI importable sin efectos, argumentos y comandos intactos; tests base en verde.

### Fase 1 — Infraestructura y API

- `core/process_runner.py`: subprocesos sin shell, grupos de procesos, cancelación, lectura dual.
- `core/settings.py`, `core/profiles.py`, `core/storage.py` (base), `core/archive.py`.
- `core/jobs.py` con estados, cola serial, logs con secuencia, cancelación.
- `core/server.py`: host/origin/token, JSON limitado, rutas, errores, estáticos seguros.
- Endpoints base y pruebas API con servidor real en puerto efímero.
- **Cierre:** servidor funcional y testeado, sin bloquear HTTP, seguridad básica activa.

### Fase 2 — Interfaz e inspección

- `core/inspector.py` asíncrono, límites, timeout, cancelación, normalización de entradas.
- UI completa: tema, layout, lista, teclado, filtro, selección, perfiles, destino, errores,
  skeletons, toasts, modales y responsive.
- Pruebas de parseo/validación y análisis real de un video/playlist autorizado.
- **Cierre:** playlist real listada, selección con clic/espacio/flechas y filtros correctos.

### Fase 3 — Audio

- Descarga estructurada y progreso real; MP3/M4A/OPUS/FLAC/original.
- Carátula, etiquetas, MusicBrainz opcional con caché, validación FFprobe/ID3.
- Prueba real de MP3 320 con portada y etiquetas.
- **Cierre:** audio web con paridad funcional con el CLI y formatos previstos.

### Fase 4 — Video

- AVI XVID + MP3, MP4 sin recodificar/remultiplexado, MP3 adicional, original opcional.
- Dimensiones/FPS/calidad, progreso FFmpeg, temporales, validación técnica.
- Pruebas sintéticas y una conversión real autorizada si la red lo permite.
- **Cierre:** AVI/MP4 técnicamente válidos y opciones completas.

### Fase 5 — Gestor avanzado

- Estados completos, progreso global/individual, velocidad/ETA, reintentos, resumen.
- Cancelación con grupos de procesos, sin huérfanos; recuperación al recargar; logs filtrables.
- Pruebas de cola, fallo, cancelación y reintento.
- **Cierre:** playlist con errores/cancelaciones gestionada de forma controlada.

### Fase 6 — Almacenamiento y Linux

- Detección de montajes, espacio, navegador backend, creación de carpetas, FAT32, desconexión.
- Organización (plana/artista/álbum/playlist), ASCII, nombres reservados, colisiones.
- Políticas de duplicados y registro persistente; lanzador `ytmusic-web`, `.desktop`, apertura segura.
- **Cierre:** guardado correcto en destinos disponibles; pruebas de límites FAT32 y permisos.

### Fase 7 — Estabilización y entrega

- Suite `unittest` completa, integración, pruebas reales autorizadas y FFprobe.
- Revisión UI/seguridad/rendimiento/accesibilidad; regresión CLI.
- Documentación: README, ARCHITECTURE, API, COMPATIBILITY, TESTING, CHANGELOG.
- **Cierre:** app funcional, documentada, con pendientes físicos declarados.

### Fase 8 — Rediseño UX/UI 1.1.0

- Shell compacto y responsive; destino y botón de descarga siempre visibles en
  1366×768, con configuración avanzada plegable y registro desplegable.
- Lista única de playlist/trabajo con selección, progreso y resultado en la misma
  fila; densidad compacta/normal, filtros por estado, orden y seguimiento.
- Estados semánticos, avisos agrupados, resumen con tiempos por etapa, diagnóstico
  del motor y guía Deno.
- Backend mínimo: `client_key`, tiempos por etapa y diagnóstico de runtimes.
- Pruebas de UI en varios viewports, listas reales/sintéticas y capturas before/after.
- **Cierre:** flujo de descarga completo sin listas duplicadas, sin avisos repetidos
  y sin barras rojas en canciones completadas; motor, CLI y API conservados. Deno
  local detectado y yt-dlp actualizado durante la validación.

## 5. Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| YouTube cambia y faltan formatos por no tener deno | Mensajes claros, documento de solución, no ocultar degradación |
| FAT32 4 GiB por archivo | Estimación previa, comprobación de tamaño final y error controlado |
| USB desconectado durante trabajo | Comprobar espacio/escritura por canción, fallar ítem sin corromper definitivos |
| Cancelación deja procesos hijos | `start_new_session` + killpg, timeout y SIGKILL; pruebas |
| Path traversal / CSRF / DNS rebinding | Token, Host/Origin, rutas allowlist, límites y tests |
| Metadatos inventados por MusicBrainz | Umbral de similitud del CLI, caché y solo campos fiables |
| Conversión AVI lenta o pesada | Progreso real, advertencia, cancelación y un solo trabajador |
| Colisiones/sobrescritura | staging + `os.replace` atómico, política explícita y confirmación |
| Pruebas reales limitadas por red | Tests sintéticos con FFmpeg y evidencia real cuando sea posible |

## 6. Pruebas previstas

- Unitarias: CLI, inspector, downloader, converter, metadata, jobs, storage, archive, validation,
  settings, API, seguridad.
- Integración sintética: MP3, AVI, MP4/remux y carátulas generadas con FFmpeg.
- Real autorizada: video Big Buck Bunny (Blender Foundation, CC BY 3.0) para inspección y audio;
  AVI corto con sección de descarga si es viable. Evidencia FFprobe en `docs/TESTING.md`.
- Manual: UI en navegador, teclado, recarga, carpeta, cancelación. Si el entorno no permite
  interacción visual, se validará con HTTP y DOM estático y se declarará la limitación.

## 7. Estado de cierre (2026-11-27)

Las fases 0–8 están completadas. La suite normal ejecuta 131 tests (2 reales de red
omitidos por defecto) y la prueba real opcional pasa 2/2. Se validó la UI en Chrome
headless con CDP: análisis, lista unificada, selección, filtros, perfiles, temas,
navegador de carpetas, recarga, cancelación, error, reintento y resumen. Se midieron
listas de 53, 100, 500 y 1000 filas; con el máximo funcional de 500 no se necesita
virtualización.

Queda pendiente únicamente la prueba física en un estéreo SoundStream y en un
USB/SD real; no se declara como realizada. El detalle de evidencias, decisiones y
problemas corregidos está en `PROGRESS.md` y `docs/TESTING.md`.

Repositorio publicado de 1.0.0: <https://github.com/DilsonZM/YTMusicWeb> (rama
`main`, tag `v1.0.0`). Los cambios de 1.1.0 quedan preparados en el árbol de
trabajo; no se han publicado ni etiquetado sin autorización expresa.
