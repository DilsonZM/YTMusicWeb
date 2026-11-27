# Roadmap

Este documento describe direcciones posibles; no es una promesa de entrega. La
versión estable actual es **1.1.0**.

## Completado en 1.1.0

- Rediseño compacto y responsive con lista única, densidad, destino fijo, barra de
  actividad, registro plegable, resumen y diagnóstico del motor.
- Avisos de yt-dlp/Deno agrupados; estados semánticos y sin barras rojas en
  canciones completadas.
- `client_key`, tiempos por etapa, detección local de Deno y guía `docs/DENO.md`.
- Pruebas de UI en 1366×768, 1280×600, 1920×1080, tablet y móvil; listas de 53,
  100, 500 y 1000 filas, y 131 tests automatizados.

## Completado en 1.0.0

- Aplicación web local y CLI conservado.
- Inspección de vídeo, playlist, canal y YouTube Music.
- Audio MP3/M4A/OPUS/FLAC/original con metadatos, carátula y MusicBrainz opcional.
- AVI Xvid + MP3, MP4 sin recodificar y transcodificación explícita.
- Gestor serial con progreso, cancelación, reintento, logs y resumen.
- Detección de montajes Linux, navegador de carpetas y control FAT32.
- Seguridad local: token, Host/Origin, límites, CSP y publicación atómica.
- 127 tests automatizados y evidencia real de MP3/AVI/MP4.

## Próximos pasos prioritarios

### 1. Validación física

- Probar MP3 y AVI en un SoundStream 7" real.
- Probar USB/SD FAT32 real y desconexión durante una descarga.
- Documentar límites concretos de resolución, bitrate y tamaño del modelo.
- Añadir un protocolo de prueba reproducible con archivos de muestra.

### 2. Robustez del entorno YouTube

- Mantener actualizada la guía de Deno/EJS y los mensajes ante cambios de YouTube.
- Mejorar mensajes ante cambios de extracción o retos de YouTube.
- Evaluar cookies explícitas para contenido autorizado que las requiera, sin
  almacenar credenciales en la web.

### 3. Persistencia y recuperación

- Persistir el estado de trabajos para recuperarlos tras reiniciar el servidor.
- Cola reanudable con historial de trabajos y salidas.
- Limpieza automática configurable de temporales fallidos.

### 4. Audio y vídeo

- Integración opcional de `mutagen` para carátula en OPUS/FLAC.
- Perfiles de hardware configurables y verificación simulada del reproductor.
- Más pruebas de fuentes variables, VFR, HDR y resoluciones no estándar.

### 5. Distribución

- Empaquetado para Fedora/Ubuntu y dependencias declaradas.
- Instalador de lanzador y `.desktop` sin intervención manual.
- Documentación de actualización de yt-dlp.

## Fuera de alcance por ahora

- Aplicación móvil.
- Descarga desde plataformas distintas de YouTube.
- Reproducción multimedia dentro de la aplicación.
- Sincronización automática con el estéreo.
- Edición de audio (normalización, recorte).
- Cuentas, nube o multiusuario.
