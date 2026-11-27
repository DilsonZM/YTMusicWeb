# Deno y el runtime JavaScript de yt-dlp

[← Volver al README](../README.md) · [Índice de documentación](README.md)

---

YouTube exige resolver retos JavaScript para entregar algunas calidades. yt-dlp
delegó esa tarea en **EJS** y necesita un runtime JavaScript externo. Si no lo
encuentra, la descarga puede continuar con los formatos disponibles, pero faltarán
calidades o aparecerán avisos como:

```text
No supported JavaScript runtime could be found. Only deno is enabled by default...
```

YTMusic Web **no instala nada automáticamente**. Detecta el estado, agrupa el aviso y
lo muestra en la cabecera, el resumen y el diagnóstico del motor.

## 1. Comprobar el estado

```bash
yt-dlp --version
deno --version
node --version
```

En la aplicación, pulsa la píldora **Motor operativo** (o **Sin Deno**) para abrir el
diagnóstico. Allí aparecen las versiones de yt-dlp, FFmpeg, FFprobe, Deno, Node, Bun
y QuickJS, además de una recomendación.

También puedes consultar la API local:

```bash
curl -s http://127.0.0.1:8765/api/health
```

## 2. Deno (recomendado)

Requisitos actuales de yt-dlp:

| Runtime | Versión mínima | Cómo se habilita |
|---|---|---|
| **Deno** | **2.3.0** | Activado por defecto |
| Node | 22.0.0 | `--js-runtimes node` |
| QuickJS / QuickJS-NG | 2023-12-9 / cualquier NG | `--js-runtimes quickjs` |
| Bun | 1.2.11–1.3.14 | `--js-runtimes bun` (obsoleto) |

Instalación oficial de Deno en Linux (revisa el script antes de ejecutarlo):

```bash
curl -fsSL https://deno.land/install.sh | sh
```

El binario queda normalmente en `~/.deno/bin/deno`. Añade esa carpeta al `PATH` de tu
shell:

```bash
export PATH="$HOME/.deno/bin:$PATH"
```

Para que sea permanente, añade la misma línea a `~/.bashrc`, `~/.zshrc` o al archivo
de inicio de tu shell. Si tu distribución empaqueta Deno, también puedes instalarlo
con su gestor de paquetes; la versión debe ser ≥ 2.3.0.

Verifica:

```bash
deno --version
```

Reinicia YTMusic Web si ya estaba abierto y pulsa **Actualizar** en el diagnóstico.
El aviso ámbar debe desaparecer y la píldora pasar a **Motor operativo**.

### Detección automática en YTMusic Web

Al arrancar, la app añade `~/.deno/bin` a su propio `PATH` si encuentra el binario
allí. Esto evita el problema típico de un lanzador gráfico que no hereda el `PATH`
del shell. También lo comprueba `python3 ytmusic_web.py --check-deps`.

No se modifica el `PATH` del sistema ni se instala nada: solo se ajusta el entorno
del proceso del servidor y de los procesos `yt-dlp` que lanza.

## 3. Node como alternativa

Node **no se usa por defecto** en yt-dlp; hay que habilitarlo explícitamente. Añade a
tu configuración de yt-dlp (`~/.config/yt-dlp/config` en Linux):

```text
--js-runtimes node
```

O pásalo en cada ejecución del CLI. YTMusic Web no modifica esa configuración: si usas
Node, el diagnóstico seguirá recomendando Deno, pero yt-dlp podrá resolver los retos
si la configuración global está activa.

Node debe ser **22.0.0 o posterior**. En el entorno validado hay Node 22.23.4, pero
sin `--js-runtimes node` yt-dlp no lo utiliza.

## 4. EJS: scripts de resolución de retos

Además del runtime hacen falta los scripts de `yt-dlp-ejs`:

- Los binarios oficiales de yt-dlp (PyInstaller o zipimport) ya los incluyen.
- Si instalaste yt-dlp desde PyPI/pip, actualiza con el grupo por defecto:

  ```bash
  pip install -U "yt-dlp[default]"
  ```

- También puedes permitir que yt-dlp descargue EJS desde GitHub o npm en su
  configuración:

  ```text
  --remote-components ejs:github
  ```

  o, solo con Deno/Bun:

  ```text
  --remote-components ejs:npm
  ```

Mantén yt-dlp y los scripts EJS actualizados; YouTube cambia con frecuencia.

## 5. Bun y QuickJS

- **Bun** está **obsoleto** para EJS: solo se admiten versiones 1.2.11–1.3.14 y el
  soporte puede desaparecer. No se recomienda para nuevas instalaciones.
- **QuickJS** funciona con `--js-runtimes quickjs`, pero versiones antiguas pueden
  tardar minutos. El ejecutable debe llamarse `qjs` o indicarse su ruta completa.

## 6. Problemas frecuentes

| Síntoma | Comprobación |
|---|---|
| El diagnóstico no ve Deno | Comprueba `~/.deno/bin/deno --version`, reinicia la app y pulsa **Actualizar**; la app añade esa ruta automáticamente |
| `deno --version` funciona en la terminal pero no en la app | Reinicia el servidor para que vuelva a detectar `~/.deno/bin`; el lanzador no necesita el `PATH` del shell |
| Deno está instalado pero falla el reto `n` | Actualiza yt-dlp (`yt-dlp -U`); el player de YouTube y los scripts EJS cambian juntos |
| Sigue faltando calidad después de instalar Deno | Actualiza yt-dlp y los scripts EJS; revisa el registro técnico |
| Error de red al descargar EJS | Usa una instalación de yt-dlp que incluya EJS o `--remote-components ejs:github` |
| El aviso se repite por canción | En la UI 1.1.0 se agrupa en un solo aviso; el registro conserva cada línea técnica |

## 7. Referencias oficiales

- [yt-dlp — EJS setup guide](https://github.com/yt-dlp/yt-dlp/wiki/EJS)
- [Deno — Installation](https://docs.deno.com/runtime/getting_started/installation/)
- [yt-dlp — Installation](https://github.com/yt-dlp/yt-dlp/wiki/Installation)

En la validación de 1.1.0 se instaló **Deno 2.9.8** en `~/.deno/bin` y se actualizó
**yt-dlp a 2026.11.23**; un trabajo real terminó sin avisos de runtime ni de retos.
Deno no se distribuye con el repositorio ni se instala al arrancar la app.

La prueba física en el estéreo SoundStream sigue siendo independiente de este tema.
