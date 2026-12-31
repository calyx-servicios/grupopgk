# Grupo PGK Odoo 15.0

Odoo 15.0 Community. Los addons, las dependencias y las integraciones están en [docs/arquitectura.md](docs/arquitectura.md).

## Clonar el repo

`git clone --recurse-submodules --branch 15.0_staging https://github.com/calyx-servicios/grupopgk.git`

Varios submódulos usan URL SSH (`git@github.com:...`), así que hace falta una clave SSH de GitHub con acceso a los repos de Calyx.

Si ya tenés el repo clonado: `git submodule update --init --recursive`

## Ramas y despliegue

| Rama | Ambiente |
|---|---|
| `15.0` | Producción: https://grupopgk.calyx-cloud.com.ar/ |
| `15.0_staging` | Staging: https://grupopgk-staging.calyx-cloud.com.ar/ |
| `15.0_test` | Test: https://grupopgk-test.calyx-cloud.com.ar/ |

No hay despliegue automático: un push o un merge no actualiza los ambientes ni reinicia Odoo. Los workflows de `.github/workflows/` no se usan. Los submódulos y los módulos de Odoo se actualizan aparte.

## Archivo odoo.conf

Sirve de referencia para el `addons_path` e incluye todos los submódulos con addons.

`aeroo/aeroo_reports` va antes que `ingadhoc/aeroo_reports`: los dos traen `report_aeroo` y producción usa el primero.

`ingadhoc/aeroolib` también es un submódulo, pero es una librería de Python y no va en el `addons_path`.

## Dependencias de Python

`requirements.txt` tiene los paquetes de Python del proyecto, incluidas las dependencias de Odoo. Sirve para crear un entorno de desarrollo.

`pip3 install -r requirements.txt`

Si un módulo suma dependencias nuevas, agregalas ahí.

## Pylint

Para instalar el plugin de Pylint para Odoo:

`pip3 install --upgrade git+https://github.com/oca/pylint-odoo.git`
