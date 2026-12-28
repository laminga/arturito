# Arturito: núcleo

Programa que conduce un navegador real por la interfaz de una aplicación y deja evidencia de cada paso. No contiene
nada propio de ningún sitio y no necesita sus fuentes: lo particular está en la carpeta `arturito/` de cada repositorio.

## Instalación (una sola vez por máquina)

Descomprimir en una carpeta estable y ejecutar `instalar.bat`. La instalación queda enlazada a esa carpeta
(`pip install -e`): reemplazar los archivos actualiza Arturito para todos los repositorios.

## Qué pone cada repositorio

```
REPOSITORIO/arturito/
    arturito.ini          configuración (fuera del control de versiones)
    adaptador/            __init__.py expone APPLICATION (subclase de arturito.Application)
    scenarios/  datasets/  out/
    run.bat  runMobile.bat
```

## El adaptador

| Se redefine en | Para qué |
|---|---|
| `Application` (`arturito/application.py`) | Rutas, pautas, ajustes propios del `.ini`, opciones y comandos adicionales, borrado de lo creado, preparación del navegador (`prepare_context`) |
| `UserSession` (`arturito/session.py`) | Ingreso (`_perform_login`) y controles propios del sitio |
| `Scenario` (`arturito/scenario.py`) | Datos que cargan los escenarios (opcional) |

Sin adaptador rigen los valores de `Application`: sin cuentas, sin ingreso y con la ruta `inicio`. Se puede indicar
otra carpeta con `[app] adapter = ruta`, relativa a la de `arturito.ini`.

La sesión espera el reposo de la página consultando `window.__arturito.isIdle()`. Si el sitio no lo expone, espera a
que no haya pedidos de red y deja un aviso en el informe.

Si el host de `base_url` es `localhost`, `127.0.0.1` o empieza con `desa.`, no se valida el certificado SSL.

## Escenarios que filman

`Scenario(..., screen=Screen(ancho, alto, densidad))` fija la pantalla de la corrida y oculta el indicador de
Arturito, para que las imágenes sirvan como material de video. Rige sobre el `.ini` y sobre `--device`. Los `<select>`
se muestran con `appearance: base-select`, porque el desplegable nativo no sale en la filmación.

## Uso

```
python -m arturito doctor
python -m arturito run scenarios\ [--tag etiqueta] [--mobile] [--headless]
python -m arturito pack out\<escenario>\<corrida> ...
```

Los comandos se ejecutan desde la carpeta `arturito/` del repositorio. Las opciones restantes: `--help`.

## Pruebas del núcleo

```
python -m pip install pytest
python -m pytest
```
