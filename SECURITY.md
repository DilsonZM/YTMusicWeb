# Política de seguridad

## Versiones soportadas

| Versión | Soporte |
|---|---|
| 1.0.x | Sí |
| Anteriores | No |

## Alcance

YTMusic Web es una aplicación de escritorio local para un único usuario. El servidor
escucha exclusivamente en `127.0.0.1`; no está diseñado para exponerse a una red
local, a Internet ni a múltiples usuarios.

Quedan dentro del alcance de seguridad:

- Servidor HTTP, API y archivos estáticos.
- Validación de URLs, rutas y parámetros.
- Ejecución de `yt-dlp` y FFmpeg.
- Producción y publicación de archivos en disco.
- Manejo de preferencias, historial y logs.
- Interfaz web y protección XSS/CSRF.

Quedan fuera del alcance:

- Contenido descargado de YouTube y sus derechos de autor.
- Vulnerabilidades de `yt-dlp`, FFmpeg o del navegador que no podamos mitigar.
- Seguridad física del equipo o del USB/SD.
- Firmware o comportamiento de un estéreo concreto.

## Modelo de amenazas

### Supuestos

- El usuario controla la máquina y el navegador.
- El puerto escucha en loopback.
- No hay usuarios remotos legítimos.
- Los archivos multimedia descargados son contenido no confiable.

### Amenazas consideradas

| Amenaza | Mitigación |
|---|---|
| Sitio externo intenta llamar a la API local | Token de proceso, `Host`, `Origin`, `Referer` y rechazo cross-site |
| CSRF desde otra pestaña | Cabecera `X-YTMusic-Token` y `SameSite` del navegador/origen |
| DNS rebinding | Comprobación estricta de `Host` |
| Path traversal en estáticos o carpetas | Lista blanca de estáticos, resolución real y raíces permitidas |
| Inyección de argumentos | Listas de argumentos, sin `shell=True`; URLs reconstruidas desde IDs |
| Inyección HTML/XSS con títulos externos | `textContent` en el frontend y CSP |
| Peticiones gigantes o exhaustivas | Límite de 2 MiB, 1000 entradas, timeouts y un solo trabajador |
| Publicar archivos incompletos | Staging, FFprobe, fsync y renombrado atómico |
| Sobrescritura por carrera | `renameat2(RENAME_NOREPLACE)` con fallback seguro |
| Fuga de cookies/credenciales | La web no recibe ni almacena cookies; el CLI las gestiona aparte |
| Logs con secretos | No se registran tokens, cookies ni credenciales |

## Controles implementados

- Enlace loopback exclusivo por defecto.
- Token generado por proceso, inyectado solo en la página inicial local.
- Validación de métodos, tipos de contenido, longitud y JSON.
- Límite de tamaño y de número de entradas.
- Timeout de inspección y cancelación por grupo de procesos.
- Aislamiento de cada subproceso en su propia sesión (`start_new_session`).
- Rutas de salida saneadas, nombres reservados y límite de longitud.
- Sin sobrescritura de archivos sin política explícita y confirmación de reemplazo.
- CSP, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy` y `Permissions-Policy`.
- Validación de archivos con FFprobe e ID3 binario antes de marcarlos como exitosos.
- Registro de descargas solo después de validar y publicar.

## Responsabilidades del usuario

- No cambiar el bind a `0.0.0.0` ni publicar el puerto en Internet.
- No ejecutar el servidor como `root`.
- Mantener actualizados `yt-dlp` y FFmpeg.
- No descargar contenido sin autorización.
- Revisar los archivos antes de conectarlos a un equipo de audio.
- Proteger el equipo y el USB/SD físicamente.

## Reportar una vulnerabilidad

No abras un issue público con detalles explotables. Usa el reporte privado de
seguridad del repositorio:

<https://github.com/DilsonZM/YTMusicWeb/security/advisories/new>

Incluye, si es posible:

- Versión de YTMusic Web, Python, yt-dlp y FFmpeg.
- Pasos mínimos para reproducir.
- Impacto esperado y componentes afectados.
- Evidencia o propuesta de mitigación.

No incluyas cookies, tokens, credenciales ni archivos personales. El mantenimiento
del proyecto es de mejor esfuerzo; no se garantiza un plazo de respuesta.
