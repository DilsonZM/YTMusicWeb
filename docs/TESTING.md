# Pruebas y evidencia

[← Volver al README](../README.md) · [Índice de documentación](README.md)

---

Fecha de la validación: 2026-11-27.

## 1. Entorno de ejecución

| Componente | Valor |
|---|---|
| Python | 3.15.2 |
| yt-dlp | 2026.10.26 |
| FFmpeg / FFprobe | 9.0.2 |
| Mutagen | no instalado |
| deno | no instalado |
| Navegador de UI | Chrome 157.0.8103.78 (headless, Flatpak), CDP en `127.0.0.1:9224` |
| Unidad extraíble física | no disponible; `/mnt/usb` pertenece al filesystem raíz |

Los avisos de yt-dlp por falta de runtime JavaScript se registraron y se muestran al
usuario. No se instalaron dependencias automáticamente.

## 2. Suite automatizada

```bash
python3 -m unittest discover -s tests -v
```

Resultado final:

```text
Ran 127 tests in 61.755s
OK (skipped=2)
```

También se ejecutó la misma suite con **Python 3.11.16**: 127 tests, 2 opcionales
omitidos, OK. Esto respalda la matriz de integración continua (3.11 y 3.12).

Los dos tests omitidos son `tests/test_real_network.py`, que solo se ejecutan con
`YTMWEB_REAL_TESTS=1` para no depender de la red ni descargar sin intención. Ejecución
real opcional:

```bash
YTMWEB_REAL_TESTS=1 python3 -m unittest -v tests.test_real_network
```

Resultado:

```text
test_inspect_real_video ... ok
test_real_audio_pipeline ... ok
Ran 2 tests in 36.001s
OK
```

### Cobertura por área

| Área | Archivo de pruebas | Qué comprueba |
|---|---|---|
| CLI heredado | `test_cli.py` | Help/version, defaults, argumentos, `--exec`, metadata, check |
| Configuración | `test_settings.py` | Defaults, validación, actualización parcial, JSON inválido, perfiles |
| Montajes/nombres/espacio | `test_storage.py` | Sanitización, navegador, permisos, publicación atómica, FAT32, espacio |
| Historial/duplicados | `test_archive.py` | Registro, archivo inexistente, destino/firma, persistencia |
| Inspección | `test_inspector.py` | URLs, video/playlist/canal, privados, truncado, timeout, cancelación |
| Descarga | `test_downloader.py` | Comandos sin shell, progreso, error permanente, cancelación |
| Conversión | `test_converter.py` | Escalado, FPS, MP3/M4A/OPUS/FLAC, AVI real, MP4 copy/transcode |
| Metadatos | `test_metadata.py` | Limpieza conservadora, artista/título, carátula, ID3, MB caído/caché |
| Validación | `test_validation.py` | FFprobe, ID3 binario, AVI, MP4, errores esperados |
| Pipeline | `test_pipeline.py` | Audio, video+MP3+original, organización, duplicados, cancelación, fallo |
| Gestor | `test_jobs.py` | Cola serial, estados, logs incrementales, cancelación, retry, progreso monotónico |
| API/seguridad | `test_api.py` | Token, Host/Origin, estáticos, traversal, límites, inspección, jobs, keep-alive |
| Procesos | `test_process_runner.py` | stdout, timeout, cancelación por grupo, límites de captura |
| Red real opcional | `test_real_network.py` | Análisis y MP3 real de Big Buck Bunny |

## 3. Evidencia real de YouTube

Contenido utilizado: **Big Buck Bunny 60fps 4K - Official Blender Foundation Short
Film**, Blender Foundation, licencia CC BY 3.0. Es contenido autorizado para pruebas
técnicas.

- URL: `https://www.youtube.com/watch?v=aqz-KE-bpKQ`
- ID de video: `aqz-KE-bpKQ`
- Análisis real: 1 entrada, duración 635 s, artista/canal `Blender`, disponible.
- Job real de audio: completado, 1/1, MP3 25.410.279 bytes.
- Job real de video 240p: completado, 1/1, tres salidas (AVI + MP3 + MP4 original).

### Job de video

Job: `3ca0e3dd-bcf0-4745-b8b8-70f573bd0cb4` (servidor local, ya reiniciado; los
archivos de evidencia se conservaron en `/tmp/ytmw-real-video2`).

Destino y archivos:

```text
Blender - Big Buck Bunny 60fps 4K - Official Blender Foundation Short Film.avi  58.756.388 B
Blender - Big Buck Bunny 60fps 4K - Official Blender Foundation Short Film.mp3  25.412.343 B
Blender - Big Buck Bunny 60fps 4K - Official Blender Foundation Short Film.mp4  19.890.837 B
```

SHA-256:

```text
9a95e73b89d0a57ffe936adffccd825ab17514fc683f262b2f0a44d5337e0b54  *.avi
a713256d26dc32429aba1eef7878dd980d5c52fbe9bf659075ced591c5aff03c  *.mp3
ef82d0dd0da6eadfb14352d3c840c3fce70dd1ee11c962d750fa865738a726b1  *.mp4
```

Verificación:

```bash
ffprobe -v error -show_format -show_streams -of json archivo
```

AVI observado:

```text
format_name: avi
duration: 634.671020
video: mpeg4, codec_tag XVID, 426x240, yuv420p, 30/1 fps, 535066 bps
audio: mp3, 44100 Hz, 2 canales, 192000 bps
tags: title, artist=Blender, date=2014, comment=Origen: https://www.youtube.com/watch?v=aqz-KE-bpKQ
```

MP3 observado:

```text
format_name: mp3
duration: 634.624580
audio: mp3, 320000 bps, 44100 Hz, 2 canales
carátula: mjpeg adjunta, 500x281, disposition attached_pic=1
tags: title, artist=Blender, date=2014, comment=Origen...
ID3: cabecera "ID3" versión 3; bloque "TAG" al final (ID3v1)
```

MP4 observado:

```text
format_name: mov,mp4,m4a,3gp,3g2,mj2
duration: 634.624580
video: h264, avc1, 426x240, 30/1 fps
audio: aac, 44100 Hz, 2 canales, 127999 bps
tags: title, artist=Blender, date=2014, comment=Origen...
```

Este MP4 se copió/remultiplexó desde la fuente compatible, sin recodificar (método
`mp4_copy`). El test sintético `test_mp4_explicit_transcode` sí valida la
recodificación explícita H.264/AAC.

### MusicBrainz real

Llamada directa al motor del CLI con `Luis Fonsi — Despacito` (duración 228 s):

```text
elapsed 16.7 s
tags {'album': 'Despacito', 'date': '2017', 'genre': 'Latin'}
cover_bytes 79173
```

Se respetó el límite de una petición por segundo del motor y se obtuvo portada. La
caché local se probó con un lookup falso; el modo sin red se cubre con
`test_musicbrainz_down_does_not_break`.

## 4. Validación de interfaz

La UI se abrió en Chrome headless y se controló mediante CDP/Playwright:

- Carga de la página, sin errores de consola ni violaciones de CSP.
- Análisis real de un video: aparece 1 entrada, miniatura, duración 11 min,
  seleccionada por defecto; contador y estimación de tamaño correctos.
- Barra espaciadora y clic alternan la selección (comprobado 1 → 0 → 1).
- Filtro sin coincidencias: no altera la selección (sigue 1); limpiar restaura.
- Botones Todo/Nada/Invertir: 1 → 0 → 1 / 1 → 0 → 1.
- Cambio a perfil **Video para el carro**: campos y badge se actualizan; volver a
  Audio conserva el perfil modificado como personalizado cuando corresponde.
- Cambiar la carpeta de destino no cambia el perfil de formato.
- Navegador de carpetas: se abrió `/tmp`, se creó `Carpeta YTMW UI Test 2`, se
  seleccionó y el perfil permaneció `Compatible`.
- Tema claro/oscuro/sistema con persistencia en LocalStorage y API de preferencias.
- Inicio de un trabajo real desde la UI, progreso y log visibles.
- Recarga de la página durante un trabajo activo: el trabajo se recuperó y el
  progreso siguió (se observó 62% mientras convertía).
- Cancelación desde la UI con diálogo de confirmación: trabajo terminó en
  `cancelled`, resumen 1 cancelada, sin procesos yt-dlp/FFmpeg huérfanos.
- Resumen de un trabajo omitido por duplicado: muestra AVI, MP3 320 kbps/44.1 kHz/
  carátula y MP4, con tamaños; `jobSummary` visible y sin botón de cancelar.

Capturas de referencia generadas por el navegador:

- [`docs/assets/ui-dark.png`](assets/ui-dark.png)
- [`docs/assets/ui-dark-full.png`](assets/ui-dark-full.png)
- [`docs/assets/ui-light.png`](assets/ui-light.png)

## 5. Seguridad y robustez comprobadas

- `GET /api/env` sin token → 401.
- `Host: evil.example` → 403.
- `Origin: http://evil.example` → 403.
- `OPTIONS /api/settings` → 405.
- `/api/storage/browse` con `/etc` → 403 `FORBIDDEN_PATH`.
- Ruta cruda `/assets/../app.js` → 404/403.
- JSON inválido → 400 `INVALID_JSON`.
- Cuerpo mayor de 2 MiB → 413 sin leer el cuerpo.
- Content-Type incorrecto → 415.
- Cancelación/inspect con cuerpo: se consume el cuerpo y la siguiente petición
  keep-alive funciona (regresión detectada y corregida).
- `publish_atomic` no sobrescribe sin autorización; usa `renameat2(RENAME_NOREPLACE)`
  cuando está disponible y fallback seguro.
- Tras cancelar no quedaron procesos `yt-dlp`/`ffmpeg` y no se publicaron archivos.

## 6. Pendiente de prueba física

- Reproducir MP3 y AVI en un SoundStream 7" real.
- Probar USB/SD FAT32 real, desconexión durante la descarga y límite de 4 GiB.
- Verificar límites concretos de resolución, bitrate y tamaño del equipo.
- Validar cookies/edad mediante el CLI, ya que la web no las gestiona.

Estas pruebas no se declaran realizadas. La validación técnica y la simulación de
FAT32 no equivalen a compatibilidad física garantizada.
