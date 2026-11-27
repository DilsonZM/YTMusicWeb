# API de YTMusic Web

[← Volver al README](../README.md) · [Índice de documentación](README.md)

---

## 1. Generalidades

- Base: `http://127.0.0.1:8765` (puerto configurable).
- Solo loopback. No CORS, no acceso desde la red.
- Formato: JSON UTF-8.
- Envoltura de éxito:

```json
{"success": true, "data": { }}
```

- Envoltura de error:

```json
{
  "success": false,
  "error": {
    "code": "INSUFFICIENT_STORAGE",
    "message": "No hay suficiente espacio disponible.",
    "details": {}
  }
}
```

Los errores `details` son opcionales y no contienen credenciales.

### Autenticación de sesión

`GET /api/health` es público (solo con Host válido) para detectar una instancia ya
arrancada. El resto de `/api/*` exige la cabecera:

```http
X-YTMusic-Token: <token>
```

El token se genera por proceso y se inyecta en el HTML inicial como
`<meta name="ytmw-token">`. No se acepta por query string. El navegador no lo guarda
en LocalStorage ni en cookies.

Además se valida:

- `Host` = `127.0.0.1:<puerto>` o `localhost:<puerto>`.
- `Origin`/`Referer` del mismo origen cuando existen.
- Rechazo de `Sec-Fetch-Site: cross-site`.
- `Content-Type: application/json` y `Content-Length` ≤ 2 MiB para cuerpos JSON.

## 2. Endpoints

| Método | Ruta | Función |
|---|---|---|
| GET | `/` | Interfaz HTML |
| GET | `/app.css`, `/app.js`, `/favicon.svg`, `/assets/*` | Estáticos con lista blanca |
| GET | `/api/health` | Estado y dependencias |
| GET | `/api/env` | Entorno, montajes, espacio, rutas XDG |
| POST | `/api/inspect` | Iniciar análisis asíncrono |
| GET | `/api/inspect/{id}` | Consultar análisis |
| POST | `/api/inspect/{id}/cancel` | Cancelar análisis |
| POST | `/api/jobs` | Crear trabajo |
| GET | `/api/jobs` | Listar trabajos |
| GET | `/api/jobs/{id}` | Estado, resultados y log incremental |
| POST | `/api/jobs/{id}/cancel` | Cancelar trabajo |
| POST | `/api/jobs/{id}/retry` | Reintentar fallidas |
| GET | `/api/settings` | Preferencias |
| PUT | `/api/settings` | Guardar preferencias parciales o completas |
| GET | `/api/profiles` | Perfiles rápidos |
| GET | `/api/storage` | Unidades y raíces |
| POST | `/api/storage/browse` | Navegar carpetas |
| POST | `/api/storage/create` | Crear subcarpeta |
| POST | `/api/storage/check` | Comprobar destino/espacio |
| POST | `/api/storage/open` | Abrir carpeta con `xdg-open` |

### 2.1 `GET /api/health`

Sin token. Respuesta `200`:

```json
{
  "success": true,
  "data": {
    "app": "ytmusic-web",
    "version": "1.1.0",
    "status": "ok",
    "ok": true,
    "dependencies": {
      "yt_dlp": {"available": true, "version": "2026.11.23", "path": "..."},
      "ffmpeg": {"available": true, "version": "...", "path": "..."},
      "ffprobe": {"available": true, "version": "...", "path": "..."},
      "deno": {"available": false, "version": null, "path": null},
      "node": {"available": true, "version": "v22.23.4", "path": "..."},
      "bun": {"available": false, "version": null, "path": null},
      "quickjs": {"available": false, "version": null, "path": null},
      "mutagen": {"available": false, "version": "opcional"},
      "xdg_open": {"available": true, "version": "disponible"}
    },
    "diagnostics": {
      "python": "3.15.2",
      "platform": "Linux-...",
      "architecture": "x86_64",
      "warnings": [
        "Deno no está instalado. Node está disponible, pero yt-dlp no lo usa por defecto..."
      ],
      "js_runtimes": {
        "deno": {"available": false, "version": null, "path": null},
        "node": {"available": true, "version": "v22.23.4", "path": "..."},
        "bun": {"available": false, "version": null, "path": null},
        "quickjs": {"available": false, "version": null, "path": null}
      }
    },
    "uptime_seconds": 12,
    "server_time": "2026-11-27T15:00:00Z",
    "port": 8765
  }
}
```

`status` es `degraded` si falta yt-dlp, FFmpeg o FFprobe. Las dependencias se cachean
al arrancar. Añade `?refresh=1` para recalcularlas y detectar, por ejemplo, Deno
instalado después de abrir la app:

```text
GET /api/health?refresh=1
```

El botón **Actualizar** del diálogo de diagnóstico usa esa variante; la carga normal
de la interfaz usa la caché para arrancar en milisegundos.

### 2.2 `GET /api/env`

Devuelve `platform`, `python`, `home`, `user`, `default_output` (último destino
guardado), `default_info`, `mounts`, `allowed_roots`, `paths` (config/data/cache/
settings/archive), `limits`, `archive` y `server_time`.

Cada montaje incluye `mountpoint`, `device`, `fstype`, `label`, `total`, `used`,
`free`, `percent_used`, `writable`, `removable`, `fat32`, `options`.

### 2.3 Inspección

`POST /api/inspect`

```json
{
  "url": "https://www.youtube.com/watch?v=aqz-KE-bpKQ",
  "max_entries": 500,
  "timeout": 120,
  "wait": false
}
```

- `url`: video, playlist, canal, YouTube Music; se valida el dominio y la forma.
- `max_entries`: 1–1000. Por defecto, preferencia guardada.
- `timeout`: 10–600 s.
- `wait`: si es `true`, bloquea ese hilo HTTP hasta terminar y devuelve el resultado
  final; si no, devuelve `202` con el ID.

Respuesta `202`:

```json
{
  "success": true,
  "data": {
    "inspection_id": "f2041873623e4ca1ab05c2c85e629542",
    "status": "running",
    "url": "https://www.youtube.com/watch?v=aqz-KE-bpKQ",
    "created_at": 1795793308.77,
    "updated_at": 1795793308.77,
    "result": null,
    "error": null,
    "warnings": []
  }
}
```

`GET /api/inspect/{id}` devuelve `status`: `running`, `completed`, `failed` o
`cancelled`. En `completed`, `result` tiene:

```json
{
  "source_url": "...",
  "kind": "video",
  "playlist": {
    "id": "...", "title": "...", "uploader": "...", "count": 1,
    "returned_count": 1, "truncated": false,
    "known_duration": 635.0, "unknown_duration_count": 0
  },
  "entries": [
    {
      "id": "aqz-KE-bpKQ", "video_id": "aqz-KE-bpKQ",
      "title": "Big Buck Bunny...", "artist": "Blender", "channel": "Blender",
      "duration": 635.0, "url": "https://www.youtube.com/watch?v=aqz-KE-bpKQ",
      "thumbnail": "https://i.ytimg.com/...",
      "available": true, "availability": "public"
    }
  ],
  "warnings": []
}
```

`duration` es `null` cuando no se conoce; no se convierte silenciosamente en 0. Las
entradas privadas/eliminadas tienen `available: false` y un `id` sintético
`unavailable-N` que nunca se envía como URL de descarga.

`POST /api/inspect/{id}/cancel` solicita la cancelación; el proceso yt-dlp se
termina por grupo. El cuerpo es opcional.

**Decisión de compatibilidad:** la especificación original describía una inspección
síncrona. Se implementa el flujo asíncrono recomendado por el prompt maestro y se
acepta `"wait": true` para obtener el resultado final en una sola petición.

### 2.4 Crear trabajo

`POST /api/jobs` (`202`):

```json
{
  "items": [
    {
      "client_key": "video_id:0",
      "id": "video_id",
      "video_id": "video_id",
      "title": "Nombre de canción",
      "artist": "Artista",
      "channel": "Canal",
      "url": "https://www.youtube.com/watch?v=video_id",
      "duration": 240,
      "thumbnail": "https://i.ytimg.com/...",
      "available": true
    }
  ],
  "mode": "audio",
  "profile": "car_audio",
  "playlist_title": "Mi playlist",
  "audio": {
    "format": "mp3", "quality": "320k", "sample_rate": 44100,
    "channels": 2, "cover": true, "enrich": false
  },
  "video": {
    "container": "avi", "max_height": 720, "max_fps": 30, "quality": 4,
    "audio_bitrate": "192k", "keep_original": false,
    "also_mp3": false, "allow_transcode": false
  },
  "output": {
    "directory": "/home/usuario/Music",
    "organization": "flat",
    "ascii_names": false
  },
  "duplicates": {"policy": "skip"},
  "confirm_replace": false
}
```

Reglas:

- `items`: 1–1000. Se valida/deriva el `video_id`; la URL se reconstruye desde el ID.
- `client_key` (opcional): identificador de la fila en la interfaz. Permite conservar
  la correspondencia exacta cuando una playlist repite el mismo `video_id`. Se
  sanea (solo letras, números, `_ . : -`, máximo 120 caracteres) y se conserva en
  el trabajo y en el reintento. Si falta, el servidor usa `video_id:índice`.
- `mode`: `audio` o `video`.
- `profile`: `car_audio`, `car_video`, `max_fidelity`, `video_original`, `complete`,
  `custom`.
- `audio.format`: `mp3`, `m4a`, `opus`, `flac`, `best`.
- `audio.quality`: `320k`, `256k`, `192k`, `128k`, `vbr-0`…`vbr-9` (según formato).
- `sample_rate`: `"auto"`, `44100`, `48000`; `channels`: `"auto"`, `2`, `1`.
- `video.container`: `avi`, `mp4`; `max_height`: 240, 360, 480, 720, 1080;
  `max_fps`: `"auto"`, 24, 25, 30, 60.
- `organization`: `flat`, `artist`, `artist_album`, `playlist`.
- `duplicates.policy`: `skip`, `rename`, `replace`. `replace` exige
  `confirm_replace: true`.
- El destino debe ser escribible; si no existe se crea al iniciar el trabajo.
- Se comprueba espacio estimado y FAT32 antes de aceptar. Un error de capacidad
  devuelve `409`.

Respuesta:

```json
{
  "success": true,
  "data": {
    "job_id": "uuid-del-trabajo",
    "status": "queued",
    "items": 1,
    "estimate": {"estimated_bytes": 25400000, "required_bytes": 50000000, "approximate": true},
    "storage": {"path": "/home/usuario/Music", "writable": true, "free": 123456789}
  }
}
```

### 2.5 Consultar trabajo

`GET /api/jobs/{id}?cursor=0&logs=1`

```json
{
  "success": true,
  "data": {
    "job_id": "...",
    "status": "running",
    "status_label": "En curso",
    "created_at": "...",
    "started_at": "...",
    "finished_at": null,
    "current_item_id": "27da7a1acbd2",
    "config": { },
    "items": [
      {
        "item_id": "27da7a1acbd2",
        "client_key": "aqz-KE-bpKQ:0",
        "video_id": "aqz-KE-bpKQ",
        "title": "...",
        "status": "downloading",
        "progress": {
          "stage": "download", "percent": 22.4, "indeterminate": false,
          "downloaded_bytes": 1012345, "total_bytes": 4520000,
          "speed": 312000.0, "eta_seconds": 11.2
        },
        "message": "Descargando fuente de YouTube…",
        "error": null,
        "warnings": [],
        "outputs": [],
        "attempts": 1,
        "timings": {"downloading": 2.41, "converting": 1.08}
      }
    ],
    "counts": {
      "total": 1, "completed": 0, "failed": 0, "skipped": 0,
      "cancelled": 0, "pending": 0, "active": 1, "processed": 0
    },
    "progress": {
      "percent": 22.4, "approximate": true, "total": 1, "processed": 0,
      "current_stage": "download", "current_stage_label": "Descargando",
      "current_item_percent": 22.4, "current_item_indeterminate": false,
      "download_speed": 312000.0, "download_eta": 11.2,
      "elapsed_seconds": 12, "eta_seconds": null
    },
    "summary": {
      "files": [], "outputs": 0, "bytes": 0,
      "destination": "/home/usuario/Music", "elapsed_seconds": 12,
      "retry_of": null,
      "timings": {"downloading": 2.41, "converting": 1.08, "tagging": 0.32}
    },
    "logs": {
      "entries": [{"seq": 1, "ts": "...", "level": "INFO", "message": "...", "item_id": null}],
      "next_cursor": 1,
      "first_cursor": 1,
      "truncated": false,
      "dropped": 0,
      "capacity": 4000
    }
  }
}
```

Estados de trabajo: `queued`, `running`, `cancelling`, `completed`,
`completed_with_errors`, `cancelled`, `failed`.

Estados de canción: `pending`, `inspecting`, `downloading`, `converting`,
`enriching`, `tagging`, `validating`, `saving`, `completed`, `skipped`, `failed`,
`cancelled`.

`timings` acumula segundos por etapa activa (descarga, conversión, enriquecimiento,
etiquetado, validación, publicación). En `summary.timings` se suman todos los
elementos del trabajo. Las etapas sin medición no aparecen.

Log incremental: envía `cursor=next_cursor` para recibir solo entradas nuevas. Si
`truncated` es `true`, el buffer recortó entradas antiguas; el cliente debe asumir un
hueco y puede recargar el historial visible.

`GET /api/jobs?limit=20` devuelve `{jobs: [...], active_job_id: "..."}`. `limit` se
limita a 100.

### 2.6 Cancelar y reintentar

`POST /api/jobs/{id}/cancel` (cuerpo opcional): pasa a `cancelling`, termina el grupo
de procesos actual y detiene la cola. Responde `409` si el trabajo ya terminó.

`POST /api/jobs/{id}/retry`: crea un trabajo nuevo solo con las canciones `failed`,
conservando la configuración original y el `client_key` de cada fila. Las salidas ya
validadas se reutilizan mediante el historial. Respuesta `202` con
`{job_id, status, retry_of}`. `409` si no hay fallidas.

### 2.7 Preferencias y perfiles

`GET /api/settings` devuelve el objeto completo:

```json
{
  "version": 1,
  "theme": "dark",
  "profile": "car_audio",
  "mode": "audio",
  "audio": {"format": "mp3", "quality": "320k", "sample_rate": 44100,
            "channels": 2, "cover": true, "enrich": false},
  "video": {"container": "avi", "max_height": 720, "max_fps": 30, "quality": 4,
            "audio_bitrate": "192k", "keep_original": false,
            "also_mp3": false, "allow_transcode": false},
  "output": {"directory": "/home/usuario/Music", "organization": "flat", "ascii_names": false},
  "duplicates": {"policy": "skip"},
  "inspection": {"max_entries": 500, "timeout": 120}
}
```

`PUT /api/settings` acepta un objeto parcial; se fusiona con los valores actuales y se
valida antes de escribir de forma atómica en `~/.config/ytmusic-web/settings.json`.

`GET /api/profiles` devuelve los seis perfiles con `id`, `name`, `description`,
`badge` y `config` (o `null` para `custom`).

### 2.8 Almacenamiento

`GET /api/storage`:

```json
{
  "mounts": [{"mountpoint": "/run/media/usuario/USB", "fstype": "vfat",
              "free": 123456, "writable": true, "fat32": true, "removable": true}],
  "roots": ["/home/usuario", "/media/usuario", "/media", "/mnt", "/tmp", "/var/tmp"],
  "default_output": "/home/usuario/Music",
  "fat32_max_file": 4294967295
}
```

`POST /api/storage/browse`:

```json
{"path": "/home/usuario/Music"}
```

Devuelve `path`, `parent`, `entries` (`name`, `path`, `writable`), `roots`,
`storage` y `truncated`. Solo rutas bajo las raíces permitidas; `/etc` responde `403`
con `FORBIDDEN_PATH`.

`POST /api/storage/create`:

```json
{"parent": "/home/usuario/Music", "name": "Rock"}
```

Crea una sola subcarpeta con nombre saneado; no acepta separadores ni `..`.

`POST /api/storage/check` (extra, usado por la UI):

```json
{"path": "/run/media/usuario/USB"}
```

Devuelve `storage` y, si recibe `items` y configuración, `capacity` con estimación y
errores de espacio/FAT32.

`POST /api/storage/open` (extra): `{"path": "..."}` abre una carpeta existente con
`xdg-open`, sin shell.

## 3. Códigos de error principales

| HTTP | Código | Situación |
|---|---|---|
| 400 | `VALIDATION_ERROR` | Campo o combinación no válida |
| 400 | `INVALID_URL` | URL no pertenece a YouTube o forma incorrecta |
| 400 | `INVALID_ITEM` / `INVALID_ITEM_URL` | Elemento de trabajo no válido |
| 400 | `UNKNOWN_PROFILE` | Perfil inexistente |
| 400 | `REPLACE_CONFIRMATION_REQUIRED` | Política replace sin confirmación |
| 401 | `UNAUTHORIZED` | Token ausente/incorrecto |
| 403 | `INVALID_HOST`, `INVALID_ORIGIN`, `CROSS_SITE` | Origen/Host no local |
| 403 | `FORBIDDEN_PATH` | Ruta de navegación/creación fuera de raíces |
| 404 | `NOT_FOUND` | Recurso, inspección o trabajo inexistente |
| 405 | `METHOD_NOT_ALLOWED` | Método/OPTIONS no admitido |
| 409 | `INSUFFICIENT_STORAGE` | Espacio estimado insuficiente |
| 409 | `FAT32_FILE_TOO_LARGE` | Salida > 4 GiB − 1 en FAT32 |
| 409 | `JOB_FINISHED` | Cancelar un trabajo terminado |
| 409 | `RETRY_NOT_AVAILABLE` | No hay fallidas o trabajo activo |
| 411 | `LENGTH_REQUIRED` | Falta Content-Length |
| 413 | `PAYLOAD_TOO_LARGE` | Cuerpo > 2 MiB |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | Content-Type no JSON |
| 429 | `TOO_MANY_JOBS` | Demasiados trabajos activos (10) |
| 500 | `INTERNAL_ERROR` | Error no controlado, sin filtrar trazas |

Durante un trabajo, los errores por canción se reflejan en `item.error` con código y
mensaje comprensibles; el detalle técnico queda en los logs.

## 4. Límites

- 1000 elementos por inspección/trabajo.
- 1000 entradas máximas por inspección, timeout 10–600 s.
- 2 MiB de cuerpo JSON.
- 4000 entradas de log por trabajo (se descartan las más antiguas).
- 10 trabajos activos en cola.
- Un solo trabajador multimedia a la vez.
- Longitud de nombres finales: 120 caracteres (incluida extensión).
- FAT32: 4 GiB − 1 byte por archivo.

## 5. Ejemplos con `curl`

```bash
TOKEN=$(curl -s http://127.0.0.1:8765/ | grep -o 'ytmw-token" content="[^"]*' | cut -d'"' -f3)

curl -s -H "X-YTMusic-Token: $TOKEN" http://127.0.0.1:8765/api/env

curl -s -X POST http://127.0.0.1:8765/api/inspect \
  -H "X-YTMusic-Token: $TOKEN" -H "Content-Type: application/json" \
  -d '{"url":"https://www.youtube.com/watch?v=aqz-KE-bpKQ"}'

curl -s -H "X-YTMusic-Token: $TOKEN" \
  "http://127.0.0.1:8765/api/jobs/<job_id>?cursor=0"
```

El token se obtiene de la página local; no se debe registrar ni compartir. Para probar
fuera del navegador se puede extraer con el comando anterior, pero es un token de
proceso y cambia al reiniciar el servidor.
