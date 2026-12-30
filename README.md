# Grupo PGK Odoo 15.0

Odoo 15.0 Community. Los addons, las dependencias y las integraciones están en [docs/arquitectura.md](docs/arquitectura.md).

## Clonar el repo

`git clone --recurse-submodules --branch 15.0_test https://github.com/calyx-servicios/grupopgk.git`

Varios submódulos usan URL SSH (`git@github.com:...`), así que hace falta una clave SSH de GitHub con acceso a los repos de Calyx.

Si ya tenés el repo clonado: `git submodule update --init --recursive`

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
- `submodules/ingadhoc/multi-company` no existe en esta rama.
- Faltan estos submódulos:
  - `calyx-servicios`: `cybrosys-calyx`, `l10n-ar`, `multi-company`, `odoo-utils`
  - `ingadhoc`: `aeroo_reports`
  - `OCA`: `credit-control`, `crm`, `dms`, `helpdesk`, `server-backend`, `sign`, `social`, `timesheet`

## Dependencias de Python

`requirements.txt` tiene los paquetes de Python del proyecto, incluidas las dependencias de Odoo. Sirve para crear un entorno de desarrollo.

`pip3 install -r requirements.txt`

`datareader_customer_receipts` también necesita `boxsdk`, que todavía no está en el archivo.

Si un módulo suma dependencias nuevas, agregalas ahí.

## Pylint

Para instalar el plugin de Pylint para Odoo:

`pip3 install --upgrade git+https://github.com/oca/pylint-odoo.git`
