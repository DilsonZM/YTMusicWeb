# Guía de contribución

Gracias por querer mejorar YTMusic Web. El proyecto prioriza estabilidad, seguridad,
compatibilidad con el CLI y una interfaz clara por encima de añadir funciones
rápidamente.

## Antes de empezar

- Abre un issue para cambios grandes, de arquitectura o de UX.
- Los cambios pequeños y bien probados pueden enviarse directamente como pull request.
- No incluyas contenido multimedia descargado sin autorización.
- No publiques credenciales, cookies, tokens ni rutas personales.

## Requisitos de desarrollo

- Linux.
- Python 3.11+.
- `yt-dlp`, FFmpeg y FFprobe en `PATH` para pruebas multimedia.
- Navegador moderno para verificar la interfaz.
- Sin dependencias Python nuevas: el backend usa la biblioteca estándar.

Comprueba el entorno:

```bash
python3 ytmusic_web.py --check-deps
python3 ytmusic.py --check
```

## Estructura

| Ruta | Responsabilidad |
|---|---|
| `ytmusic.py` | CLI heredado; no debe romperse |
| `core/` | Backend, API, jobs, pipeline, almacenamiento y validación |
| `web/` | Interfaz HTML/CSS/JS vanilla |
| `tests/` | Suite `unittest`; los tests reales son opcionales |
| `docs/` | Documentación técnica |

Lee [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) antes de tocar el pipeline o el
gestor de trabajos.

## Estilo

- Python: PEP 8 razonable, tipos claros, funciones pequeñas y errores con código.
- Sin `shell=True`, `os.system`, `eval` ni concatenación de comandos.
- JavaScript vanilla, sin frameworks, sin CDN y sin `innerHTML` con datos externos.
- CSS con variables y componentes existentes; mantén el responsive y los estados
  focus/hover/disabled.
- Mensajes de usuario en español; logs técnicos pueden ser concisos.
- No añadir dependencias Python obligatorias sin discutirlo antes.
- No usar emojis como sustitutos de iconos SVG en la interfaz.

## Pruebas obligatorias

```bash
python3 -m unittest discover -s tests -v
```

- La suite debe quedar en verde.
- Añade o actualiza tests para cada comportamiento nuevo.
- Las pruebas reales de red son opcionales y usan contenido autorizado:

```bash
YTMWEB_REAL_TESTS=1 python3 -m unittest -v tests.test_real_network
```

- No presentes mocks como descargas reales. Distingue claramente entre probado,
  simulado y pendiente.
- Las pruebas no deben escribir en `~/Music`, en el historial del usuario ni en
  dispositivos externos.

## Cambios en seguridad

- No debilites el token, la validación de `Host`/`Origin`, los límites de tamaño ni
  la lista de raíces del navegador de carpetas.
- Toda ruta final debe permanecer dentro del destino y ser saneada.
- No introduzcas sobrescrituras implícitas.
- Reporta problemas sensibles según [`SECURITY.md`](SECURITY.md), no en un issue
  público.

## Pull requests

Incluye:

- Descripción del problema y de la solución.
- Archivos afectados.
- Cómo se probó, con comandos y resultados.
- Capturas si cambia la interfaz.
- Limitaciones o trabajo pendiente.

Antes de enviar:

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile core/*.py ytmusic.py ytmusic_web.py
node --check web/app.js        # si Node está instalado
```

El repositorio no tiene una licencia de reutilización definida todavía; si vas a
reutilizar el código fuera de una contribución, consulta antes con el autor.
