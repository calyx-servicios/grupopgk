# Grupo PGK Odoo 15.0

Odoo 15.0 Community. See [docs/arquitectura.md](docs/arquitectura.md) for the addons, dependencies and integrations.

## Clone

`git clone --branch 15.0_staging https://github.com/calyx-servicios/grupopgk.git`

Then, inside the repository:

`git submodule update --init $(git config -f .gitmodules --get-regexp '\.path$' | awk '{print $2}')`

Do not use `--recurse-submodules` on this branch: `submodules/calyx-servicios/datareader-box` has no URL in `.gitmodules` and the command stops with an error.

Several submodules use SSH URLs (`git@github.com:...`), so a GitHub SSH key with access to the Calyx repositories is required.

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
- These submodules are missing:
  - `calyx-servicios`: `cybrosys-calyx`, `datareader-box`, `l10n-ar`, `odoo-utils`
  - `ingadhoc`: `aeroo_reports`
  - `OCA`: `automation`, `bank-statement-import`, `credit-control`, `crm`, `dms`, `helpdesk`, `server-backend`, `server-tools`, `sign`, `social`, `timesheet`

`ingadhoc/aeroolib` is also a submodule, but it is a Python library and does not go in the `addons_path`.

## Python requirements

On this branch the Python packages are split into two files:

- `requirement.txt`: Odoo dependencies and submodules.
- `requirements.txt`: `boxsdk` and `urllib3`, used by `datareader_customer_receipts`. Its `urllib3` range includes the version pinned in `requirement.txt`.

`pip3 install -r requirement.txt -r requirements.txt`

Consider to add there if a module has new dependencies.

## Pylint

To install the Odoo Pylint plugin:

`pip3 install --upgrade git+https://github.com/oca/pylint-odoo.git`
