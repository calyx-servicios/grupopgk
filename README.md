# Grupo PGK Odoo 15.0

Odoo 15.0 Community. Los addons, las dependencias y las integraciones están en [docs/arquitectura.md](docs/arquitectura.md).

## Clonar el repo

`git clone --branch 15.0_staging https://github.com/calyx-servicios/grupopgk.git`

Después, dentro del repo:

`git submodule update --init $(git config -f .gitmodules --get-regexp '\.path$' | awk '{print $2}')`

No uses `--recurse-submodules` en esta rama: `submodules/calyx-servicios/datareader-box` no tiene URL en `.gitmodules` y el comando se corta con un error.

Varios submódulos usan URL SSH (`git@github.com:...`), así que hace falta una clave SSH de GitHub con acceso a los repos de Calyx.

## Ramas y despliegue

| Rama | Ambiente |
|---|---|
| `15.0` | Producción: https://grupopgk.calyx-cloud.com.ar/ |
| `15.0_staging` | Staging: https://grupopgk-staging.calyx-cloud.com.ar/ |
| `15.0_test` | Test: https://grupopgk-test.calyx-cloud.com.ar/ |

Cada push a una de estas ramas ejecuta `git pull` en el servidor y reinicia el contenedor de Odoo de ese ambiente (ver `.github/workflows/`). Los workflows no ejecutan `git submodule update` ni actualizan módulos de Odoo.

## Archivo odoo.conf

Sirve de referencia para el `addons_path`. Está incompleto, revisalo antes de usarlo:

- `submodules/CybroOdoo/CybroAddons` no existe. El submódulo actual es `submodules/calyx-servicios/cybrosys-calyx`.
- Faltan estos submódulos:
  - `calyx-servicios`: `cybrosys-calyx`, `datareader-box`, `l10n-ar`, `odoo-utils`
  - `ingadhoc`: `aeroo_reports`
  - `OCA`: `automation`, `bank-statement-import`, `credit-control`, `crm`, `dms`, `helpdesk`, `server-backend`, `server-tools`, `sign`, `social`, `timesheet`

`ingadhoc/aeroolib` también es un submódulo, pero es una librería de Python y no va en el `addons_path`.

## Dependencias de Python

En esta rama los paquetes de Python están separados en dos archivos:

- `requirement.txt`: dependencias de Odoo y de los submódulos.
- `requirements.txt`: `boxsdk`, que usa `datareader_customer_receipts`, y `urllib3`, con un rango compatible con la versión fijada en `requirement.txt`.

`pip3 install -r requirement.txt -r requirements.txt`

Si un módulo suma dependencias nuevas, agregalas ahí.

## Pylint

Para instalar el plugin de Pylint para Odoo:

`pip3 install --upgrade git+https://github.com/oca/pylint-odoo.git`
