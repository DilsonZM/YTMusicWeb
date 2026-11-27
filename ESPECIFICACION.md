# Especificación del proyecto — Descargador para estéreo de auto (SoundStream 7")

## 1. Resumen

Herramienta para descargar música y video desde YouTube, con todos los metadatos de la canción
(título, artista, álbum, año, pista, género y carátula), pensada para reproducirse en un estéreo
de auto **SoundStream** instalado en un **Chevrolet Sail**, con pantalla de **7 pulgadas**, usando
USB/SD (normalmente FAT32).

El proyecto empezó como un script de terminal (`ytmusic.py`) y evoluciona a una **aplicación web
local** que permite pegar una playlist, elegir qué canciones descargar y ver el progreso canción a
canción.

## 2. Contexto y objetivo

- El usuario quiere bajar música de YouTube "en la mejor calidad y con toda la información de la canción".
- La reproducción final ocurre en un estéreo de auto, no en un reproductor de PC.
- El flujo debe ser dinámico: preguntar la playlist, listar los videos, permitir deseleccionar y
  mostrar el avance de cada descarga.
- Debe poder elegir entre audio (MP3) y video, y en el caso de video decidir entre convertirlo a
  AVI o conservar el MP4 original.

## 3. Requisitos pedidos por el usuario

1. Script para descargar música de YouTube en la mejor calidad disponible.
2. Incluir toda la información de la canción (etiquetas) y, si es posible, carátula.
3. Compatibilidad con reproductor SoundStream de un Sail, pantalla de 7 pulgadas.
4. El script debe ser dinámico:
   - Preguntar la playlist.
   - Mostrar la lista de videos.
   - Dejar **todas las canciones seleccionadas por defecto**.
   - Permitir quitar una canción con la **barra espaciadora**.
   - Mostrar el avance de descarga **canción a canción**.
   - Preguntar si se quiere cambiar el formato.
   - Preguntar si se mantiene el video o se baja solo el MP3 en máxima calidad.
   - Si es video, preguntar si se convierte a **AVI** o se mantiene el **MP4**.
5. Evaluar si hacer un software con interfaz gráfica o mantener la terminal.

## 4. Decisiones de diseño tomadas

- **Interfaz:** aplicación **web local** en el navegador, usando solo la biblioteca estándar de
  Python (sin Flask ni dependencias nuevas). Se descarta por ahora la TUI y la GUI nativa.
- **Salida de video:** **AVI con Xvid + MP3** como opción principal para el estéreo, con opción de
  conservar el **MP4 original** sin recodificar.
- **Resolución máxima de video:** **720p**.
- **Salida de audio:** **MP3 CBR 320 kbps, 44.1 kHz, estéreo** por compatibilidad.
- **El CLI actual se conserva**: `ytmusic.py` sigue funcionando como herramienta de terminal.

## 5. Estado actual

Ya implementado y probado:

- `ytmusic.py`: descargador de terminal.
- Descarga la mejor pista de audio y la convierte a MP3 CBR 320 kbps, 44.1 kHz, estéreo.
- Etiquetas ID3v2.3 + ID3v1.
- Carátula JPEG incrustada de hasta 500×500.
- Separación automática de "Artista - Canción" desde el título.
- Limpieza de texto de relleno: `(Official Video)`, `[Lyrics]`, `| Label`, canales `- Topic`, `VEVO`.
- Nombres de archivo compatibles con FAT32/Windows.
- `--enrich` opcional: completa álbum, año, pista, género y portada con MusicBrainz y Cover Art Archive.
- Archivo de descargas para no repetir canciones.

Prueba real realizada con un video de YouTube:

- MP3 320 kbps, 44100 Hz, 2 canales.
- Carátula `mjpeg` incrustada de 500×500.
- Etiquetas: título, artista (`Luis Fonsi`), álbum (`Despacito`), año (`2017`), género (`Latin`).
- ID3v2.3 + ID3v1 confirmados con `ffprobe`.

## 6. Alcance funcional

### 6.1 Analizar playlist

- Acepta URL de playlist, de canal o de un video suelto.
- Obtiene la lista con `yt-dlp --flat-playlist -J`.
- Muestra título de la lista, cantidad de videos y duración total.
- Un video suelto se muestra como una lista de una sola entrada.

### 6.2 Selección de canciones

- Todas las entradas vienen marcadas por defecto.
- La barra espaciadora alterna la selección de la fila enfocada.
- Clic también alterna la selección.
- Filtro de texto para buscar por título o canal.
- Botones: seleccionar todo, seleccionar nada, invertir selección.
- Contador de seleccionadas y duración total seleccionada.

### 6.3 Modos de salida

Al continuar, la aplicación pregunta:

- **Solo audio**: descargar MP3 en máxima calidad.
- **Video**: mantener el video.

Si se elige video, se pregunta además:

- **Convertir a AVI** (Xvid + MP3, 720p máximo), recomendado para el estéreo.
- **Mantener MP4 original** sin recodificar.
- **Generar también el MP3** de cada canción (opcional).

### 6.4 Audio

- Formatos ofrecidos: MP3 (por defecto), M4A, OPUS, FLAC.
- Calidad MP3: 320 kbps por defecto; también 256 kbps o VBR 0–10.
- Carátula incrustada: sí por defecto, JPEG de hasta 500 px.
- Enriquecimiento con MusicBrainz: opcional, activable desde la interfaz.
- Etiquetas: título, artista, álbum, año, pista, disco, género, comentario con la URL de origen.

### 6.5 Video

- Descarga el mejor video disponible con altura máxima de 720p.
- Conversión a AVI:
  - Contenedor AVI.
  - Video MPEG-4 Parte 2 con etiqueta `XVID`.
  - Audio MP3 (`libmp3lame`) a 192 kbps, 44.1 kHz, estéreo.
  - Escalado a 1280×720 como máximo, conservando proporción y dimensiones pares.
  - Metadatos RIFF: título, artista, año.
- Opción de conservar el MP4 descargado sin recodificar.
- La interfaz advierte que recodificar a AVI pierde calidad y tarda más.

### 6.6 Carpeta de destino

- Valor por defecto: `~/Music`.
- Detección de unidades extraíbles montadas y su espacio libre.
- Posibilidad de escribir cualquier ruta.
- Verificación de espacio suficiente antes de empezar.

### 6.7 Progreso de descarga

- Progreso global: canción actual de total (`n/N`).
- Una fila por canción con estado:
  - pendiente,
  - descargando,
  - convirtiendo,
  - etiquetando,
  - listo,
  - error,
  - cancelado.
- Por canción: porcentaje, velocidad y tiempo estimado.
- Etapa actual del proceso.
- Botón para cancelar el trabajo completo.
- Panel de log plegable con la salida de `yt-dlp` y `ffmpeg`.

### 6.8 Resumen final

- Cantidad de éxitos, errores y canceladas.
- Ruta de destino.
- Lista de archivos generados.
- Botón para reintentar solo las canciones fallidas.

## 7. Arquitectura

### 7.1 Componentes

- `ytmusic_web.py`: servidor HTTP local, API JSON y gestor de trabajos.
- `web/index.html`, `web/app.css`, `web/app.js`: interfaz web vanilla.
- `ytmusic.py`: motor reutilizable (comandos de metadatos, carátula, enriquecimiento, post-proceso).

### 7.2 API

- `GET /`: sirve la interfaz.
- `GET /api/env`: unidades montadas, espacio libre y valores por defecto.
- `POST /api/inspect`: analiza una URL y devuelve las entradas de la lista.
- `POST /api/jobs`: crea un trabajo de descarga y devuelve `job_id`.
- `GET /api/jobs/<id>`: estado completo, progreso por canción y log incremental.
- `POST /api/jobs/<id>/cancel`: cancela el trabajo en curso.

Ejemplo de entrada para crear un trabajo:

```json
{
  "items": [
    {"id": "kJQP7kiw5Fk", "title": "Despacito ft. Daddy Yankee", "url": "https://youtu.be/kJQP7kiw5Fk"}
  ],
  "mode": "audio",
  "audio": {"format": "mp3", "quality": "320k", "cover": true, "enrich": false},
  "video": {"container": "avi", "keep_original": false, "also_mp3": false, "max_height": 720},
  "output": "/run/media/usuario/USB/Musica",
  "archive": true
}
```

### 7.3 Concurrencia y cancelación

- Un hilo trabajador procesa las canciones en serie.
- Cada canción es un subproceso de `yt-dlp` con argumentos en lista (sin `shell=True`).
- La conversión AVI es otro subproceso de `ffmpeg` con progreso por `-progress pipe:1`.
- Cancelar termina el subproceso actual y detiene la cola.
- La interfaz consulta el estado periódicamente; el log se entrega de forma incremental.

### 7.4 Seguridad

- El servidor escucha solo en `127.0.0.1`.
- Validación de rutas para los archivos estáticos.
- Sin ejecución de comandos por shell.
- Límite de tamaño en las peticiones JSON.
- Sin credenciales almacenadas; las cookies de navegador son opcionales y se pasan a `yt-dlp`.

## 8. Especificaciones técnicas

Audio:

- Contenedor: MP3 (MPEG-1 Layer III).
- Bitrate: CBR 320 kbps (configurable a 256 kbps o VBR).
- Frecuencia: 44 100 Hz.
- Canales: 2 (estéreo).
- Etiquetas: ID3v2.3 y ID3v1.
- Carátula: JPEG, máximo 500×500, incrustada como `attached_pic`.

Video AVI:

- Contenedor: AVI.
- Video: `mpeg4`, etiqueta `XVID`.
- Audio: MP3 192 kbps, 44 100 Hz, estéreo.
- Resolución: hasta 1280×720, proporción conservada, dimensiones pares.
- Metadatos: RIFF INFO (título, artista, año).

Nombres de archivo:

- Plantilla por defecto: `%(artist,uploader)s - %(title)s.%(ext)s`.
- Compatibles con Windows/FAT32.
- Longitud limitada a 120 caracteres.
- Opción de nombres solo ASCII para máxima compatibilidad.

Organización opcional:

- Subcarpetas por artista.

Control de duplicados:

- Archivo de descargas (`--download-archive`).
- No sobrescribir archivos existentes.

## 9. Compatibilidad con el estéreo (SoundStream 7" / Chevrolet Sail)

- El estéreo se alimenta normalmente por USB o SD en FAT32.
- MP3 es el formato con mayor compatibilidad; se evita Opus/FLAC por defecto.
- ID3v2.3 se usa porque muchos equipos de auto no leen ID3v2.4.
- La carátula se limita a 500 px para que la pantalla de 7" la muestre sin problemas.
- Audio a 44.1 kHz estéreo para evitar fallos con equipos que no aceptan 48 kHz.
- AVI Xvid + MP3 es una de las combinaciones de video más aceptadas por estos equipos.
- Se recomienda probar primero un archivo AVI en el equipo antes de descargar una lista completa,
  porque algunos modelos limitan el bitrate o la resolución.

Nota honesta sobre "máxima calidad": YouTube entrega el audio en Opus de aproximadamente
130–160 kbps. Convertir a MP3 320 kbps no añade calidad real; se hace por compatibilidad con el
estéreo. Si se quiere la máxima fidelidad posible, la opción `best` conserva el audio original,
pero muchos equipos de auto no lo reproducen.

## 10. Archivos a crear o modificar

- `ytmusic.py` (existente): motor de descarga y post-proceso; se conserva el CLI.
- `ytmusic_web.py` (nuevo): servidor, API y gestor de trabajos.
- `web/index.html` (nuevo): estructura de la interfaz.
- `web/app.css` (nuevo): estilos.
- `web/app.js` (nuevo): lógica de selección, opciones y progreso.
- `ytmusic-web` (nuevo, opcional): lanzador de la aplicación.
- `ytmusic-web.desktop` (nuevo, opcional): acceso con doble clic.
- `ESPECIFICACION.md` (este documento).

## 11. Criterios de aceptación

1. Al pegar una playlist se muestran todos los videos con su duración y todas las casillas marcadas.
2. La barra espaciadora y el clic quitan y ponen canciones de la selección.
3. Se puede elegir entre solo audio y video.
4. En modo video se puede elegir AVI o MP4 original, y opcionalmente generar también el MP3.
5. La descarga muestra progreso global y por canción, con velocidad y ETA.
6. Se puede cancelar a mitad y el proceso se detiene correctamente.
7. El MP3 resultante tiene 320 kbps, 44.1 kHz, estéreo, ID3v2.3, carátula y etiquetas completas.
8. El AVI resultante tiene video Xvid, audio MP3 44.1 kHz estéreo, resolución máxima 720p y metadatos.
9. Al terminar se muestra un resumen con éxitos y errores, y se pueden reintentar las fallidas.
10. El CLI `ytmusic.py` sigue funcionando igual que antes.

## 12. Validación planificada

- Analizar una playlist real corta y comprobar entradas y duraciones.
- Descargar un audio y un video de prueba en `/tmp`.
- Verificar el MP3 con `ffprobe`: códec, bitrate, frecuencia, canales, portada y versión de ID3.
- Verificar el AVI con `ffprobe`: contenedor, códec de video, códec de audio, resolución y metadatos.
- Probar deselección de canciones, cancelación a mitad y reintento de fallidas.
- Probar la selección de carpeta en una unidad extraíble.
- Confirmar que el CLI existente no se rompió.

## 13. Dependencias

- `yt-dlp` (instalado).
- `ffmpeg` y `ffprobe` (instalados).
- Python 3 con biblioteca estándar (sin paquetes externos).
- Opcional: `deno` para mejorar la disponibilidad de formatos de YouTube.
- Opcional: `mutagen` para carátula en OPUS/FLAC.

## 14. Fuera de alcance (por ahora)

- Aplicación móvil.
- Descarga desde otras plataformas distintas de YouTube.
- Sincronización automática con el estéreo.
- Edición de audio (normalización, recorte, etc.).
- Reproducción dentro de la aplicación.

## 15. Riesgos y notas

- YouTube cambia con frecuencia; se recomienda mantener `yt-dlp` actualizado.
- Algunos videos requieren cookies del navegador (edad, región, cuenta).
- MusicBrainz limita a una petición por segundo; el enriquecimiento añade unos segundos por canción.
- Convertir a AVI recodifica y puede tardar más que la propia descarga.
- El álbum y el género de MusicBrainz pueden no coincidir con la edición que el usuario conoce;
  por eso el enriquecimiento es opcional.

## 16. Futuras mejoras

- Interfaz gráfica nativa GTK o TUI alternativa.
- Historial de descargas y cola reanudable.
- Perfiles rápidos: "estéreo de auto", "máxima calidad", "solo audio".
- Detección automática del modelo de estéreo y límites recomendados.
- Verificación opcional del archivo final simulando el reproductor.
