# PROMPT MAESTRO — DESARROLLO DE YTMUSIC WEB

## 1. Rol y objetivo

Actúa como arquitecto de software y desarrollador full stack senior especializado en Python, Linux, JavaScript, UX/UI, yt-dlp, FFmpeg y procesamiento multimedia.

Tu misión es evolucionar el CLI existente `ytmusic.py` hacia **YTMusic Web**, una aplicación web local profesional para descargar, organizar, convertir y etiquetar audio y video de YouTube cuyo uso esté autorizado. Está orientada especialmente a un estéreo SoundStream de 7 pulgadas instalado en un Chevrolet Sail, con USB/SD normalmente en FAT32, pero debe admitir otros formatos, calidades, resoluciones y destinos.

Lee `ESPECIFICACION.md` como documento base y aplica los requisitos ampliados de este prompt. Entrega una aplicación realmente funcional, no una maqueta ni una prueba de concepto.

## 2. Estado actual

Según la especificación, `ytmusic.py` ya funciona y ha sido probado con una descarga real:

- Descarga mediante yt-dlp y conversión a MP3 CBR de 320 kbps, 44.100 Hz, estéreo.
- Etiquetas ID3v2.3 + ID3v1 y carátula JPEG incrustada de hasta 500 × 500 px.
- Identificación de artista y título, limpieza de títulos y nombres compatibles con FAT32/Windows.
- Enriquecimiento opcional con MusicBrainz y Cover Art Archive.
- Archivo de descargas para evitar duplicados.

La conversión AVI es nueva y todavía no ha sido validada. yt-dlp, FFmpeg y FFprobe están instalados según lo indicado. Antes de modificar archivos, inspecciona el repositorio y confirma el estado real del código y del entorno; no asumas que la documentación coincide exactamente con la implementación.

## 3. Principios obligatorios

- No reescribir desde cero funcionalidades que ya funcionan. Conservar completamente el CLI, sus argumentos, valores por defecto y comportamiento. Reutilizar el motor de descarga, procesamiento y metadatos.
- Modularizar con responsabilidades reales, priorizando mantenibilidad, estabilidad, seguridad, rendimiento y UX.
- Backend exclusivamente con biblioteca estándar de Python; frontend HTML5/CSS3/JavaScript Vanilla. Sin React, Angular, Vue, Node.js, Flask, Django, FastAPI, Electron ni Docker. Sin dependencias Python nuevas obligatorias ni base de datos si JSON es suficiente.
- No usar `shell=True`, concatenación insegura de comandos ni ejecutar como root. No exponer el servidor a la red local o Internet.
- No sobrescribir archivos existentes sin autorización explícita, ni eliminar fuentes antes de verificar los resultados finales. No modificar destructivamente archivos ajenos al proyecto.
- No utilizar agentes hijos ni delegar tareas a otros agentes.
- No entregar botones ficticios, resultados simulados como reales, funciones incompletas, TODO críticos ni código temporal abandonado.
- Ejecutar pruebas reales y automatizadas antes de declarar completada una fase; usar únicamente contenido autorizado para pruebas de descarga.
- No crear commits, publicar cambios ni modificar repositorios remotos sin autorización explícita.

## 4. Arquitectura tecnológica

**Backend:** Python 3, `http.server.ThreadingHTTPServer`, `BaseHTTPRequestHandler`, `threading`, `queue`, `subprocess`, `pathlib`, `json`, `logging`, `shutil`, `tempfile`, `signal`, `uuid`, `urllib`, `unittest` y demás biblioteca estándar necesaria.

**Frontend:** HTML semántico, CSS Grid/Flexbox, variables CSS, SVG, Fetch API y LocalStorage únicamente para preferencias de interfaz no sensibles. Sin CDN.

**Multimedia:** yt-dlp para inspección y descarga; FFmpeg para conversión y procesamiento; FFprobe para validación; MusicBrainz y Cover Art Archive opcionales.

**Comunicación:** API REST/JSON local, polling de progreso, logs incrementales con números de secuencia, un hilo trabajador dedicado. El backend es la fuente de verdad del estado.

```text
Navegador (HTML/CSS/JS)
        ↓ API JSON
Servidor HTTP (127.0.0.1)
        ↓
Gestor de trabajos / cola serial
        ↓
yt-dlp → FFmpeg → Metadatos → FFprobe
        ↓
Disco local / USB / SD
```

## 5. Estructura del proyecto

Adapta esta estructura al repositorio existente. Evita modularización artificial y conserva las interfaces públicas del CLI.

```text
ytmusic/                     # raíz existente del proyecto
├── ytmusic.py
├── ytmusic_web.py
├── ytmusic-web
├── ytmusic-web.desktop
├── core/
│   ├── __init__.py
│   ├── inspector.py
│   ├── downloader.py
│   ├── converter.py
│   ├── metadata.py
│   ├── jobs.py
│   ├── process_runner.py
│   ├── profiles.py
│   ├── storage.py
│   ├── settings.py
│   ├── archive.py
│   └── validation.py
├── web/
│   ├── index.html
│   ├── app.css
│   ├── app.js
│   ├── favicon.svg
│   └── assets/
├── tests/
│   ├── __init__.py
│   ├── test_cli.py
│   ├── test_inspector.py
│   ├── test_downloader.py
│   ├── test_converter.py
│   ├── test_jobs.py
│   ├── test_storage.py
│   ├── test_metadata.py
│   ├── test_archive.py
│   ├── test_validation.py
│   └── test_api.py
├── docs/
│   ├── ARCHITECTURE.md
│   ├── API.md
│   ├── COMPATIBILITY.md
│   └── TESTING.md
├── ESPECIFICACION.md
├── PLAN.md
├── PROGRESS.md
├── CHANGELOG.md
├── README.md
└── .gitignore
```

## 6. UX/UI — Prioridad alta

Diseña una aplicación multimedia profesional con apariencia de software de escritorio. Toma como referencias conceptuales Spotify, gestores de descargas modernos y aplicaciones nativas Linux, sin copiar sus interfaces.

- Tema oscuro predeterminado, claro opcional y modo según el sistema.
- Paleta coherente, contraste accesible, tipografía legible, iconos SVG consistentes, bordes moderados, animaciones discretas y estados hover/focus/active/disabled.
- Diseño responsive, buen aprovechamiento del escritorio, panel de configuración accesible mientras se navegan playlists largas.
- Tooltips, skeleton loaders, estados vacíos y de error, notificaciones discretas y navegación completa por teclado.
- Evitar formularios genéricos, saturación de tarjetas, colores estridentes, gradientes/sombras excesivas, tablas administrativas anticuadas, espacios desperdiciados y emojis en lugar de iconos.

Distribución orientativa:

```text
┌────────────────────────────────────────────────────────────────┐
│ YTMusic Web                   Estado del motor | Configuración │
├────────────────────────────────────────────────────────────────┤
│ URL de YouTube                                  [ Analizar ]   │
├───────────────────────────────────────┬────────────────────────┤
│ PLAYLIST                              │ CONFIGURACIÓN          │
│ Buscar canción...                     │ Perfil rápido          │
│ Todo | Nada | Invertir                │ Audio / Video          │
│ ✓ Miniatura  Canción 1       04:30   │ Formato y calidad      │
│ ✓ Miniatura  Canción 2       03:25   │ Metadatos y carátula   │
│ ○ Miniatura  Canción 3       05:10   │ Destino USB/SD/disco   │
│ 2 seleccionadas · Duración · Tamaño   │ Espacio disponible     │
│                                       │ [ Descargar 2 ]       │
├───────────────────────────────────────┴────────────────────────┤
│ Progreso global | Velocidad | ETA | Estado por canción         │
├────────────────────────────────────────────────────────────────┤
│ Registro de actividad                                 Expandir │
└────────────────────────────────────────────────────────────────┘
```

En pantallas pequeñas, reorganizar los paneles sin perder funcionalidades.

## 7. Análisis de URLs y playlists

Aceptar video individual, playlist, canal y URL compatible de YouTube Music. Emplear inicialmente:

```bash
yt-dlp --flat-playlist -J URL
```

Usar extracción complementaria cuando sea necesario, sin descargar archivos multimedia durante la inspección. Un video individual se normaliza como una lista de una entrada.

```json
{
  "id": "video_id",
  "title": "Título de la canción",
  "artist": null,
  "channel": "Canal",
  "duration": 240,
  "url": "https://www.youtube.com/watch?v=video_id",
  "thumbnail": null,
  "available": true
}
```

Mostrar título de la playlist, cantidad total, duración conocida, miniaturas, título, artista/canal, duración individual y disponibilidad. Identificar entradas privadas, eliminadas o restringidas cuando sea posible. Duración desconocida debe mostrarse explícitamente, sin tratarla silenciosamente como cero.

Establecer límites configurables y timeout de análisis para canales grandes. Mostrar actividad, permitir cancelar, evitar solicitudes duplicadas, informar errores comprensibles y mantener la interfaz fluida.

## 8. Selección dinámica

Todas las entradas disponibles seleccionadas por defecto. Permitir clic, barra espaciadora sobre la fila enfocada, flechas de navegación, todo/nada/invertir, selección de resultados filtrados y búsqueda por título/artista/canal. Mostrar contador, duración total conocida y estimación de almacenamiento.

Espacio no debe desplazar la página al alternar una fila ni interferir con la escritura en inputs. El filtro no debe modificar selecciones anteriores. Para playlists grandes, actualizar filas de manera eficiente sin reconstruir toda la interfaz.

## 9. Perfiles rápidos

| Perfil | Configuración |
|---|---|
| Audio para el carro (predeterminado) | MP3 CBR 320 kbps, 44.100 Hz, estéreo, ID3v2.3 + ID3v1, carátula JPEG ≤500 px y nombres FAT32 |
| Video para el carro | AVI MPEG-4 Parte 2/XVID, MP3 192 kbps, 44.100 Hz estéreo, hasta 720p, resolución/FPS configurables |
| Máxima fidelidad | Mejor fuente de audio, conservar códec original cuando sea posible, sin recodificaciones innecesarias |
| Video original | MP4, preferir H.264/AAC, hasta 720p por defecto, sin recodificar cuando sea posible |
| Descarga completa | AVI + MP3 320 kbps + metadatos/carátula, conservar MP4 opcionalmente |
| Personalizado | Control individual de parámetros |

Los perfiles rellenan los controles y permiten modificarlos después. Mostrar el formato realmente obtenido.

## 10. Motor de audio

Reutilizar las funciones de `ytmusic.py`. Formatos disponibles: MP3, M4A/AAC, OPUS, FLAC y original sin recodificar cuando sea posible.

Calidad MP3: CBR 320 (por defecto), 256, 192, 128 kbps; VBR configurable 0–9. Permitir frecuencia de muestreo, canales, carátula, enriquecimiento y organización por artista/álbum. Mostrar únicamente controles aplicables al formato seleccionado.

Informar que convertir audio comprimido de YouTube a MP3 320 kbps o FLAC no recupera calidad perdida; MP3 320 se usa principalmente por compatibilidad. FLAC es sin pérdidas en su codificación, no convierte una fuente con pérdidas en audio de mayor fidelidad.

## 11. Metadatos y carátulas

Cuando estén disponibles de manera confiable, incorporar título, artista, artista del álbum, álbum, año/fecha, pista, disco, género, compositor, comentario, URL de origen y carátula. No inventar datos faltantes.

Limpiar términos de relleno como Official Video, Official Music Video, Official Audio, Lyrics, Letra, HD, 4K, VEVO y Topic. Tratar Remastered con cuidado. Preservar invitados, remixes, versiones en vivo, remasterizaciones y ediciones que identifiquen la grabación.

**MusicBrainz opcional:** búsqueda por artista/título, comparación de duración, evaluación de coincidencia, caché local, timeout, límite de frecuencia (máximo una petición por segundo según la especificación), manejo de indisponibilidad y conservación de datos válidos. No sobrescribirlos con coincidencias débiles. Un fallo de enriquecimiento no debe necesariamente invalidar una descarga.

**Carátulas:** JPEG para perfil del auto, hasta 500 × 500 px, conservar proporciones, no aumentar imágenes pequeñas, incrustación real según el formato. No asumir que OPUS/FLAC/M4A utilizan ID3. Si no se puede incrustar, informar la limitación sin declarar éxito ficticio. No introducir dependencias obligatorias para resolverlo.

## 12. Motor de video

Implementar AVI XVID y MP4 original o remultiplexado sin recodificación cuando sea posible. MKV, MOV y demás formatos quedan fuera de la primera versión como salidas finales.

Selección orientativa de fuente:

```text
bv*[height<=720]+ba/b[height<=720]
```

Adaptar al perfil, disponibilidad y límites configurados. Para MP4 priorizar H.264/AAC. No garantizar MP4 sin recodificación si no hay fuentes compatibles: explicar el caso y ofrecer una opción explícita, no cambiar la extensión ni recodificar silenciosamente.

### AVI

- Contenedor AVI, códec `mpeg4` (MPEG-4 Parte 2), etiqueta `XVID`, pixel format `yuv420p`.
- Audio `libmp3lame`, 192 kbps, 44.100 Hz, estéreo.
- Dimensiones pares, conservar proporción, no aumentar resolución de la fuente.
- Metadatos RIFF INFO (título, artista, año) cuando sean compatibles.
- Control razonable de calidad de video y parámetros de compatibilidad.

| Perfil | Resolución máxima |
|---|---|
| Baja | 426 × 240 |
| Compatibilidad | 640 × 360 |
| Equilibrada | 854 × 480 |
| Alta | 1280 × 720 |

FPS: conservar origen o limitar a 24, 25 o 30 FPS, sin aumentar FPS de origen. Perfil del auto: máximo 30 FPS inicialmente, sujeto a prueba física.

Comando orientativo (ajustar según la fuente y parámetros; el filtro debe impedir reescalado hacia arriba):

```bash
ffmpeg \
  -i entrada.mp4 \
  -map 0:v:0 \
  -map 0:a:0 \
  -vf "scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2" \
  -c:v mpeg4 \
  -vtag XVID \
  -pix_fmt yuv420p \
  -q:v 4 \
  -c:a libmp3lame \
  -b:a 192k \
  -ar 44100 \
  -ac 2 \
  -progress pipe:1 \
  -nostats \
  salida.avi
```

Construir argumentos mediante listas de Python. Permitir AVI, MP4, conservar MP4 además del AVI, generar MP3 adicional, seleccionar resolución, FPS y calidad. Reutilizar fuentes para no descargar dos veces si es posible. Advertir que AVI recodifica, tarda y pierde calidad.

**Flujo:** descargar fuente → verificar → convertir → incorporar metadatos → validar con FFprobe → guardar destino → registrar éxito → limpiar temporales. No eliminar la fuente si la conversión falla antes de validar el resultado. Mantener originales solicitados.

## 13. Gestor de trabajos

Gestor thread-safe con UUID, fecha de creación, configuración, destino, entradas, estado general, progreso, resultados individuales, errores, logs, archivos generados y fecha final. Un único trabajador procesa una canción a la vez; HTTP permanece disponible. Locks para proteger el estado.

Estados del trabajo:

```text
queued, running, cancelling, completed, completed_with_errors, cancelled, failed
```

Estados por canción:

```text
pending, inspecting, downloading, converting, enriching, tagging,
validating, saving, completed, skipped, failed, cancelled
```

Centralizar transiciones coherentes. No depender exclusivamente de textos de logs para determinar estados internos. Registrar resultados por archivo cuando se soliciten varias salidas.

## 14. Progreso en tiempo real

Global: seleccionadas, procesadas, completadas, pendientes, fallidas, omitidas, canceladas, canción actual, porcentaje, tiempo transcurrido, velocidad y ETA cuando sea calculable. Diferenciar progreso por canciones procesadas del progreso de la canción activa.

Individual: miniatura, título, artista, estado, barra/porcentaje, velocidad, ETA, tamaño descargado y error.

- yt-dlp: `--newline`, `--progress-template` con formato propio estructurado, `--print after_move` para ruta final. Manejar correctamente etapas y descargas de múltiples streams.
- FFmpeg: `-progress pipe:1`, interpretar tiempo procesado respecto a duración de FFprobe. Evitar bloqueos por buffers stdout/stderr.
- Etapas no medibles: indicador indeterminado; nunca inventar porcentaje, velocidad o ETA.
- Polling 500–1000 ms durante actividad, reducir frecuencia en reposo y evitar solicitudes superpuestas. Actualizar filas parcialmente.

## 15. Cancelación y recuperación

Botón visible para cancelar trabajo. Solicitar confirmación cuando corresponda; pasar a `cancelling`; terminar proceso actual y grupo de procesos (incluidos hijos FFmpeg), aplicar terminación forzada tras espera limitada si no responde, detener cola, conservar archivos completos, limpiar parciales de forma segura, marcar pendientes como canceladas y mostrar resumen.

En Linux utilizar sesiones/grupos de procesos apropiados; no dejar huérfanos. Manejar cancelación antes/durante la creación del proceso y durante enriquecimiento/validación. Cerrar una pestaña no cancela el trabajo. Recargar el navegador recupera trabajo activo. Recuperación tras reinicio del servidor puede quedar para una versión posterior, pero el registro persistente nunca debe declarar exitosos archivos incompletos.

## 16. Reintentos y errores

Permitir reintentar únicamente canciones fallidas, conservando configuración original. Si una canción genera varios archivos, recuperar solo salidas faltantes cuando sea posible.

Reintentos automáticos limitados y configurables para timeouts, interrupciones de conexión y errores transitorios. No repetir indefinidamente errores permanentes: video eliminado, formato incompatible, URL inválida, permisos insuficientes o disco lleno. Mostrar mensaje comprensible y detalle técnico en log.

## 17. Almacenamiento y USB/SD

Destino por defecto `~/Music`. Detectar puntos de montaje reales en Linux, incluyendo `/run/media/$USER/`, `/media/$USER/`, `/media/` y `/mnt/`. No asumir que toda carpeta allí es una unidad extraíble.

Mostrar nombre, montaje, filesystem, capacidad, uso, espacio libre, permisos y barra de almacenamiento. Permitir selección de unidades, rutas manuales, navegador de carpetas implementado por backend, creación autorizada de subcarpetas, recordar último destino y refrescar unidades. No depender de un input HTML para obtener rutas absolutas del host.

Validar existencia o creación autorizada, escritura, espacio disponible y estimado, límite FAT32 de 4 GiB menos un byte por archivo, desconexiones, nombres reservados, longitud y colisiones. Comprobar espacio durante el trabajo y considerar temporales/copias adicionales. Si fuente y destino están en filesystems distintos, copiar a un parcial en destino, comprobar integridad y publicar nombre final de forma segura, sin sobrescribir por carrera. No escribir directamente al definitivo mientras se convierte.

## 18. Organización de archivos

Opciones:

```text
Musica/Artista - Canción.mp3
Musica/Artista/Canción.mp3
Musica/Artista/Álbum/01 - Canción.mp3
Musica/Nombre de playlist/Artista - Canción.avi
```

Mantener nombres compatibles Windows/FAT32, longitud limitada (120 caracteres según especificación), Unicode cuando corresponda y opción ASCII. Evitar rutas que escapen del destino, nombres reservados, caracteres inválidos y colisiones. No confiar en títulos externos como componentes de ruta sin sanitización.

## 19. Duplicados

No usar solo el ID de YouTube como criterio global. Una canción puede existir en MP3, AVI, MP4, distintas calidades o destinos.

Registro: ID origen, formato, perfil/parámetros relevantes, destino, ruta final y validación. Si el archivo registrado no existe, permitir nueva descarga. Políticas: omitir existentes, crear nombre diferente, reemplazar únicamente con autorización explícita.

Registrar éxito solo después de validar y guardar resultados. Conservar mecanismo de archivo de descargas del CLI; evitar que un registro previo del CLI bloquee indebidamente una salida web de distinto formato o destino.

## 20. API REST

| Método | Endpoint | Función |
|---|---|---|
| GET | `/` | Interfaz |
| GET | `/api/health` | Estado y dependencias |
| GET | `/api/env` | Entorno y almacenamiento |
| POST | `/api/inspect` | Iniciar análisis |
| GET | `/api/inspect/{id}` | Consultar análisis asíncrono |
| POST | `/api/inspect/{id}/cancel` | Cancelar análisis |
| POST | `/api/jobs` | Crear trabajo |
| GET | `/api/jobs` | Listar trabajos |
| GET | `/api/jobs/{id}` | Estado, resultados y log incremental |
| POST | `/api/jobs/{id}/cancel` | Cancelar |
| POST | `/api/jobs/{id}/retry` | Reintentar |
| GET | `/api/settings` | Consultar preferencias |
| PUT | `/api/settings` | Guardar preferencias |
| GET | `/api/profiles` | Perfiles |
| GET | `/api/storage` | Almacenamiento |
| POST | `/api/storage/browse` | Navegar carpetas |
| POST | `/api/storage/create` | Crear carpeta autorizada |

Documentar contratos, esquemas, errores y códigos HTTP. Validar todos los parámetros también en backend. `POST /api/inspect` puede devolver un ID para análisis asíncrono; documentar la decisión y su compatibilidad con la especificación. Log incremental mediante cursor/secuencia, sin retransmitir todo.

Ejemplo de creación:

```json
{
  "items": [
    {"id": "video_id", "title": "Nombre de canción", "url": "https://www.youtube.com/watch?v=video_id"}
  ],
  "mode": "video",
  "profile": "car_video",
  "audio": {"format": "mp3", "quality": "320k", "sample_rate": 44100, "channels": 2, "cover": true, "enrich": false},
  "video": {"container": "avi", "max_height": 720, "max_fps": 30, "audio_bitrate": "192k", "keep_original": false, "also_mp3": true},
  "output": {"directory": "/home/usuario/Music", "organization": "artist", "ascii_names": false},
  "duplicates": {"policy": "skip"}
}
```

Ejemplos de respuesta:

```json
{"success": true, "data": {"job_id": "uuid-del-trabajo", "status": "queued"}}
```

```json
{"success": false, "error": {"code": "INSUFFICIENT_STORAGE", "message": "No hay suficiente espacio disponible."}}
```

## 21. Seguridad

Escuchar exclusivamente en `127.0.0.1:8765` (puerto configurable). Validar Host/Origin, token de sesión contra CSRF, rechazar sitios externos, sin CORS permisivo. Validar dominios y protocolos de URLs YouTube, redirecciones y recursos externos cuando corresponda. Validar rutas y estáticos contra traversal, limitar tamaño JSON, número de entradas, procesos y tiempos de ejecución.

Usar `textContent` para títulos/metadatos y escapar HTML. Prevenir inyección de comandos y opciones de CLI. Proteger configuración y logs; no exponer cookies, tokens o credenciales. Restringir endpoints de archivos a operaciones necesarias y aplicar autenticación de sesión también a lecturas sensibles. Cookies del navegador únicamente por opción explícita; no extraer, copiar ni almacenar credenciales en el proyecto.

## 22. Configuración persistente

Respetar variables XDG, con defaults:

```text
~/.config/ytmusic-web/settings.json
~/.local/share/ytmusic-web/
~/.cache/ytmusic-web/
```

Guardar tema, último formato/perfil, calidad, resolución, FPS, destino, carátula, MusicBrainz, organización y política de duplicados. Escrituras atómicas, valores por defecto y recuperación segura de JSON inválido. No almacenar secretos en preferencias.

## 23. Logs y resumen final

Panel plegable: actividad en tiempo real, filtros por nivel, copiar/exportar, autoscroll opcional, errores y detalles técnicos. Niveles INFO, SUCCESS, WARNING, ERROR, DEBUG. Limitar buffer de memoria y rotar logs persistentes cuando proceda. Redactar información sensible.

Resumen: total procesado, éxitos, fallidas, omitidas, canceladas, archivos generados, tiempo, espacio utilizado y destino. Acciones: abrir carpeta, copiar ruta, reintentar fallidas, analizar otra playlist, consultar errores y exportar resumen. Para abrir carpetas Linux, `xdg-open` con argumentos seguros y rutas validadas.

## 24. Rendimiento

Carga diferida de miniaturas, render eficiente, actualización parcial de filas, debounce de búsqueda, caché de metadatos, procesamiento fuera del hilo HTTP, logs acotados, polling adaptativo, una descarga activa a la vez, evitar recodificaciones redundantes, reutilizar fuentes y limpiar temporales antiguos de forma segura. Interfaz fluida aunque FFmpeg use intensivamente CPU. No sacrificar estabilidad por optimización prematura.

## 25. Lanzamiento e integración Linux

```bash
./ytmusic_web.py
python3 ytmusic_web.py
./ytmusic-web
./ytmusic-web --port 8765
./ytmusic-web --no-browser
./ytmusic-web --debug
./ytmusic-web --help
```

Al iniciar, verificar dependencias, puerto, instancia existente cuando sea posible, iniciar servidor, abrir navegador predeterminado salvo `--no-browser`, mostrar URL y errores de arranque. Crear lanzador ejecutable y `.desktop` para GNOME/KDE sin depender de rutas absolutas del entorno de desarrollo. Documentar instalación del acceso directo. Apagado controlado de trabajador y procesos al terminar servidor.

## 26. Validación multimedia

Validar cada archivo antes de declararlo exitoso:

```bash
ffprobe -v error -show_format -show_streams -of json archivo.mp3
```

**MP3:** existencia, tamaño positivo, códec, bitrate según perfil (CBR/VBR), frecuencia, canales, duración razonable, etiquetas y portada incrustada si fue solicitada y obtenida. Para ID3v2.3/ID3v1 comprobar además cabecera binaria y etiqueta final; FFprobe por sí solo no garantiza distinguir ambas versiones.

**AVI:** contenedor AVI, video MPEG-4, etiqueta XVID, pixel format, audio MP3, bitrate, frecuencia, canales, dimensiones, FPS cuando aplique, duración y metadatos soportados.

**MP4:** contenedor válido, códecs, audio/video presentes, resolución y duración; verificar que no se recodificó cuando se pidió conservar original.

Validación técnica no equivale a compatibilidad garantizada con SoundStream. Probar físicamente un archivo AVI antes de convertir playlists completas. Documentar límites del modelo si se conocen.

## 27. Plan de implementación obligatorio

| Fase | Tareas principales | Criterio de cierre |
|---|---|---|
| 0 — Auditoría y fundamentos | Inspeccionar repo y CLI; identificar reutilización; estado inicial, contradicciones, PLAN.md/PROGRESS.md; arquitectura; pruebas de regresión; refactor mínimo | CLI conserva comportamiento y es reutilizable sin efectos al importar |
| 1 — Infraestructura/API | Servidor HTTP, seguridad, contratos JSON, gestor básico, ejecución/cancelación de procesos, configuración, pruebas API | Servidor y contratos funcionales sin bloquear HTTP |
| 2 — Interfaz e inspección | Diseño, temas, análisis real, lista, teclado/ratón, filtros, perfiles y errores | Analiza playlists reales y selecciona correctamente |
| 3 — Audio | Integrar motor, formatos/calidades, carátula, enriquecimiento, progreso y FFprobe | Descarga web con características del CLI y formatos previstos |
| 4 — Video | Fuente, AVI, MP4, MP3 adicional, resolución/FPS, temporales y validación | AVI XVID/MP4 técnicamente válidos y opciones completas |
| 5 — Gestor avanzado | Estados, progreso, velocidad/ETA, cancelación, reintentos, resultados parciales, recuperación al recargar, logs y resumen | Gestiona una playlist completa con errores/cancelaciones controlados |
| 6 — Almacenamiento/Linux | USB/SD, espacio, navegador de carpetas, FAT32, organización, duplicados, lanzador y .desktop | Guarda correctamente en destinos disponibles |
| 7 — Estabilización/entrega | Pruebas unitarias, integración, reales autorizadas, corregir defectos, revisar UI/seguridad/rendimiento, regresión CLI y documentación | Aplicación funcional documentada con pendientes físicos identificados |

Completar criterios de cada fase antes de avanzar. MVP de audio al cierre de fase 3. No posponer garantías críticas de seguridad, almacenamiento o cancelación si son necesarias en fases anteriores.

## 28. Pruebas obligatorias

Usar `unittest` y mocks de subprocesos cuando corresponda, además de pruebas reales autorizadas. Pruebas de integración en `/tmp` o carpetas temporales seguras; no tocar archivos multimedia reales del usuario.

| Prueba | Resultado esperado |
|---|---|
| Video individual | Una entrada |
| Playlist/canal | Entradas normalizadas y análisis controlado |
| URL inválida / playlist vacía | Error comprensible / estado vacío |
| Video privado | No bloquea trabajo |
| Espacio, clic, flechas y filtros | Selecciones correctas y persistentes |
| Todo/nada/invertir | Solo entradas disponibles |
| MP3 320 | Archivo válido con parámetros esperados |
| Carátula e ID3 | Incrustación y versiones verificadas |
| MusicBrainz caído | Continúa sin enriquecimiento |
| AVI | MPEG-4/XVID + MP3, resolución y FPS correctos |
| MP4 | Sin recodificación cuando sea posible |
| Video + MP3 / conservar original | Salidas solicitadas |
| Cancelación durante descarga/conversión | Sin procesos huérfanos ni archivos finales incompletos |
| Reintento | Solo resultados fallidos |
| Duplicados | No sobrescribe; distingue formato y destino |
| USB desconectado | Error controlado |
| FAT32 | Respeta límite individual |
| Permisos insuficientes / disco lleno | Bloqueo o detención segura |
| Recarga navegador | Recupera trabajo activo |
| Petición externa / traversal / comandos inyectados | Rechazo |
| CLI existente | Sin regresiones |

Verificar UI real en navegador cuando el entorno lo permita. Si no hay USB conectado, simular casos de almacenamiento mediante mocks y declarar pendiente la prueba física. No presentar mocks como descargas reales. Registrar comandos, resultados y evidencia FFprobe.

## 29. Documentación obligatoria

- `PLAN.md`: fases, tareas, dependencias, criterios de aceptación y riesgos.
- `PROGRESS.md`: fase actual, completadas/pendientes, pruebas y resultados, problemas y decisiones.
- `README.md`: descripción, requisitos, instalación, ejecución, uso CLI/web, formatos, configuración, solución de problemas y limitaciones.
- `docs/ARCHITECTURE.md`: componentes, responsabilidades, decisiones y flujos.
- `docs/API.md`: contratos, autenticación, ejemplos y errores.
- `docs/COMPATIBILITY.md`: MP3, AVI, MP4, FAT32, restricciones, prueba técnica vs física y procedimiento SoundStream.
- `docs/TESTING.md`: ejecución de pruebas y evidencia.
- `CHANGELOG.md`: cambios relevantes por versión.

## 30. Forma de trabajo del agente

Antes de comenzar: inspeccionar el repositorio, leer `ESPECIFICACION.md`, analizar `ytmusic.py`, comprobar dependencias, revisar estado de Git preservando cambios del usuario, identificar riesgos, crear PLAN.md e iniciar fase 0.

Implementar fases secuencialmente, corregir regresiones y errores críticos, ejecutar pruebas, actualizar PROGRESS.md y documentar decisiones. Mantener el software funcional durante el desarrollo.

**Avanzar automáticamente** cuando se cumplan los criterios de aceptación de la fase anterior. No pedir autorización para decisiones técnicas rutinarias, reversibles y dentro del alcance.

Detener la operación afectada ante riesgo de pérdida de datos, acción destructiva, instalación de dependencia no autorizada, bloqueo irresoluble o contradicción crítica. Si falta acceso al estéreo o USB físico, documentar la prueba pendiente y continuar con el resto de tareas posibles; no bloquear el desarrollo completo por esa limitación. No crear commits ni publicar cambios sin autorización explícita.

## 31. Informe de entrega

Entregar resumen ejecutivo, arquitectura, archivos creados/modificados, funcionalidades nuevas y conservadas, endpoints, pruebas ejecutadas con cantidad de éxitos/fallos, evidencia FFprobe, resultados multimedia, problemas corregidos, limitaciones, riesgos de compatibilidad, instrucciones exactas de ejecución y estado final por fase. Diferenciar lo implementado, probado, simulado y pendiente. No inventar resultados ni declarar validación sin evidencia.

## 32. Definición de producto terminado

El usuario debe poder abrir YTMusic Web en Linux, pegar una URL de playlist/canal/video, visualizar canciones, deseleccionar con espacio o clic, filtrar y elegir perfiles o ajustes personalizados; seleccionar MP3, M4A, OPUS, FLAC, original o AVI/MP4; configurar calidad/resolución/metadatos, elegir destino local/USB/SD, consultar espacio, iniciar trabajo, ver progreso global e individual, cancelar, reintentar errores y consultar archivos finales técnicamente válidos. El CLI original debe seguir funcionando sin regresiones.

**Comienza ahora inspeccionando el repositorio, leyendo `ESPECIFICACION.md` y ejecutando la Fase 0. Continúa con las demás fases conforme a sus criterios de aceptación. No te limites a explicar el desarrollo: implementa realmente el software.**
