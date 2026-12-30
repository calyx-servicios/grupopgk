# Grupo PGK Odoo 15.0

Odoo 15.0 Community. See [docs/arquitectura.md](docs/arquitectura.md) for the addons, dependencies and integrations.

## Clone

`git clone --recurse-submodules --branch 15.0_test https://github.com/calyx-servicios/grupopgk.git`

Several submodules use SSH URLs (`git@github.com:...`), so a GitHub SSH key with access to the Calyx repositories is required.

For an existing clone: `git submodule update --init --recursive`

## Branches and deployment

| Branch | Environment |
|---|---|
| `15.0` | Production: https://grupopgk.calyx-cloud.com.ar/ |
| `15.0_staging` | Staging: https://grupopgk-staging.calyx-cloud.com.ar/ |
| `15.0_test` | Test: https://grupopgk-test.calyx-cloud.com.ar/ |

Every push to one of these branches runs `git pull` on the server and restarts its Odoo container (see `.github/workflows/`). The workflows do not run `git submodule update` or upgrade Odoo modules.

## odoo.conf File

Reference for the `addons_path`. It is not complete, check it before using it:

- `submodules/CybroOdoo/CybroAddons` does not exist. The current submodule is `submodules/calyx-servicios/cybrosys-calyx`.
- `submodules/ingadhoc/multi-company` does not exist on this branch.
- These submodules are missing:
  - `calyx-servicios`: `cybrosys-calyx`, `l10n-ar`, `multi-company`, `odoo-utils`
  - `ingadhoc`: `aeroo_reports`
  - `OCA`: `credit-control`, `crm`, `dms`, `helpdesk`, `server-backend`, `sign`, `social`, `timesheet`

## Python requirements

Python packages for the project, including the Odoo dependencies. Useful to create a new Python environment for development purposes.

`pip3 install -r requirements.txt`

`datareader_customer_receipts` also needs `boxsdk`, which is not listed in the file yet.

Consider to add there if a module has new dependencies.

## Pylint

To install the Odoo Pylint plugin:

`pip3 install --upgrade git+https://github.com/oca/pylint-odoo.git`
