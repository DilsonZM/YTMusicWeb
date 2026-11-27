# Documentación de YTMusic Web

Documentación técnica de la versión **1.1.0**. Para instalación y uso rápido consulta
el [README principal](../README.md).

## Índice

| Documento | Público | Contenido |
|---|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Desarrolladores | Componentes, flujo por canción, estados, concurrencia, seguridad y decisiones |
| [API.md](API.md) | Integradores | Contratos REST/JSON, autenticación, ejemplos, errores y límites |
| [COMPATIBILITY.md](COMPATIBILITY.md) | Usuarios y hardware | MP3, AVI, MP4, FAT32, nombres y procedimiento para SoundStream |
| [TESTING.md](TESTING.md) | Desarrolladores y QA | Suite, evidencia FFprobe, jobs reales, UI y pendientes físicos |
| [DENO.md](DENO.md) | Usuarios y soporte | Instalación y alternativas del runtime JavaScript de yt-dlp |
| [ROADMAP.md](ROADMAP.md) | Todos | Estado de 1.1.0 y próximos pasos no comprometidos |
| [assets/](assets/) | Todos | Capturas de interfaz y atribuciones |

## Documentos de proyecto

- [PLAN.md](../PLAN.md): fases, tareas, riesgos y criterios de aceptación.
- [PROGRESS.md](../PROGRESS.md): estado real del desarrollo, pruebas y decisiones.
- [CHANGELOG.md](../CHANGELOG.md): cambios por versión.
- [ESPECIFICACION.md](../ESPECIFICACION.md): especificación funcional original.
- [PROMPT_MAESTRO_YTMUSIC_WEB.md](../PROMPT_MAESTRO_YTMUSIC_WEB.md): requisitos técnicos ampliados.
- [SECURITY.md](../SECURITY.md): modelo de amenazas y reporte responsable.
- [CONTRIBUTING.md](../CONTRIBUTING.md): guía para contribuir.

## Convenciones

- Los comandos se ejecutan desde la raíz del repositorio salvo que se indique otra cosa.
- `~/Music` es el destino por defecto; los ejemplos usan rutas genéricas.
- Los documentos distinguen entre implementado, probado, simulado y pendiente.
- La validación técnica no equivale a compatibilidad física garantizada.
