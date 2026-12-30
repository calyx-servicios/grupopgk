# Arquitectura de Grupo PGK

Relevado sobre `calyx-servicios/grupopgk@15.0_staging`, commit `280b821`, el 30/12/2026. Las rutas citadas corresponden a ese commit. Cada rama permanente tiene su propia versión de este documento.

## Resumen

Odoo 15.0 Community con 92 addons en la raíz del repo y 44 submódulos. El repo no incluye Docker ni scripts de inicialización. La puesta en marcha común está en el [README](../README.md).

| Capa | Origen | Uso principal |
|---|---|---|
| Base | Odoo 15.0 Community | Contabilidad, ventas, compras, proyectos, horas, RRHH y CRM |
| Localización y pagos | `submodules/ingadhoc` (13) | Argentina, grupos de pago, retenciones y tipos de venta |
| Comunidad | `submodules/OCA` (22) | Mesa de ayuda, DMS, firma, hojas de horas, reportes financieros |
| Calyx | `submodules/calyx-servicios` (8) | Analítica multicompañía, retenciones, suscripciones y addons de terceros |
| Reportes | `submodules/aeroo` (1) | Aeroo Reports |
| Propia | Raíz del repo | Personalizaciones de Grupo PGK y Calyx |

`submodules/calyx-servicios/enterprise` contiene `account_accountant`, `account_reports`, `mail_enterprise`, `web_enterprise` y `web_mobile`, con licencia OEEL-1. Ningún addon propio los declara en `depends`. Su instalación por ambiente está sin verificar.

`submodules/calyx-servicios/datareader-box` está registrado en Git sin URL en `.gitmodules`, por lo que `git submodule update --init` falla. El [README](../README.md) indica cómo inicializar el resto.

```mermaid
flowchart TD
    P[Addons propios] --> C[Submódulos Calyx]
    P --> I[Submódulos ingadhoc]
    P --> O[Submódulos OCA]
    P --> B[Odoo 15.0 Community]
    C --> I
    C --> O
    C --> B
    I --> B
    O --> B
```

## Addons propios por área

| Área | Addons |
|---|---|
| Contabilidad y localización | `account_analytic_currency`, `account_ar_vat_fix`, `account_draft_invoice_report`, `account_invoice_manual_recipients`, `account_invoice_overdue_reminder_fx`, `account_lock_skip_draft`, `account_move_date`, `account_reconciliation_widget_fx`, `account_tax_totals_fix`, `account_withholding_liquidity_fix`, `calyx_l10n_ar_import_services`, `custom_state_account_move`, `invoice_without_detail`, `journal_field_without_domain`, `l10n_ar_afip_ws_ARCA`, `l10n_ar_afipws_decode`, `l10n_ar_reports_purchase_fx`, `mail_template_reminder`, `partner_identification_required` |
| Analítica y consolidación | `analytic_account_modifier`, `analytic_account_payment`, `associated_partner_employee`, `consolidation_report`, `department_analytic_account`, `labor_cost_employee`, `report_analytic_account`, `show_analytic_accounts`, `sol_analytic_account`, `unrequired_companies` |
| Ventas, cotizador y CRM | `contacts_fields`, `crm_sla_traceability`, `quoter`, `quoter_project`, `report_custom`, `sale_order_date_issue`, `sale_order_location_fields`, `sale_order_split_invoices` |
| Suscripciones | `fix_credit_note_subscription`, `fix_invoice_count_subscription`, `fix_subscription_cron`, `sale_order_subscription`, `sale_subscription_custom_fields`, `subscripcion_force_invoice`, `subscription_button`, `subscription_massive_update`, `subscription_templates` |
| Compras | `custom_purchase_order`, `purchase_own_records`, `purchase_payment_extension`, `purchase_refactoring_indicator` |
| Proyectos | `calyx_sale_project_from_order`, `custom_project`, `merge_projects`, `pgk_project_hours_visibility`, `project_contrated_hours`, `project_for_each_sol`, `project_hours_request`, `project_hours_request_calyx`, `project_income_reclassify`, `project_management_report_calyx`, `project_management_report_pgk`, `project_restricted_task_access`, `project_task_config_hierarchy`, `project_task_description_checklist`, `project_task_real_progress`, `project_task_type_workflow`, `project_task_uat_triage` |
| Horas | `calendar_view_timesheet`, `hr_employee_timesheet_entry_restrict`, `timesheet_activity_management`, `timesheet_activity_management_helpdesk`, `timesheet_activity_management_reclassify`, `timesheet_activity_management_timer`, `timesheet_odoo`, `timesheet_reclassify_odoo` |
| Mesa de ayuda | `helpdesk_estimated_delivery`, `helpdesk_motive_web`, `helpdesk_sige` |
| RRHH y documentos | `contacts_rrhh_filter`, `custom_hr_holidays`, `custom_hr_job`, `dms_employee_classification`, `hr_recruitment_pgk`, `sign_oca_custom` |
| Integraciones | `account_partner_api`, `datalogic_connector`, `datareader_customer_receipts` |
| Transversales | `automation_oca`, `bi_email_cc_scope_fix`, `custom_access_permissions`, `mail_restrict_send_button`, `res_users_partner_fields` |

- `automation_oca` y `mail_restrict_send_button` son addons de la comunidad copiados en la raíz, no submódulos.

## Cadena de proyectos, horas y consolidación

Es la parte con más dependencias entre addons propios. Un cambio en `consolidation_report`, `project_contrated_hours` o `timesheet_odoo` alcanza a los que dependen de ellos.

```mermaid
flowchart LR
    PHRC[project_hours_request_calyx] --> PHR[project_hours_request]
    PHRC --> CSP[calyx_sale_project_from_order]
    PTCH[project_task_config_hierarchy] --> PHR
    PTCH --> CSP
    PHR --> PTTW[project_task_type_workflow]
    PHR --> PCH[project_contrated_hours]
    PTTW --> PCH
    CSP --> PCH
    CSP --> PFS[project_for_each_sol]
    PCH --> CR[consolidation_report]
    CR --> TO[timesheet_odoo]
    CR --> AAC[account_analytic_currency]
    CR --> RAA[report_analytic_account]
    TAM[timesheet_activity_management] --> PTTW
    TAM --> TO
    PMR[project_management_report_calyx] --> PMP[project_management_report_pgk]
    PMP --> PCH
    PMP --> CR
    QP[quoter_project] --> PHR
    QP --> Q[quoter]
```

Fuente: `depends` de cada `__manifest__.py`.

## Dependencias externas directas

| Origen | Addons requeridos por los propios |
|---|---|
| `calyx-servicios/cybrosys-calyx` | `subscription_package`, base del área de suscripciones |
| `calyx-servicios/account-analytic` | `account_analytic_main_multi_company`, `hr_timesheet_multi_company` |
| `calyx-servicios/account-invoicing` | `payment_withholding` |
| `calyx-servicios/third-party-paid` | `bi_email_cc` |
| `ingadhoc/account-payment` | `account_payment_group`, `account_withholding` |
| `ingadhoc/odoo-argentina-ce` | `l10n_ar_afipws`, `l10n_ar_afipws_fe`, `l10n_ar_reports` |
| `ingadhoc/sale` | `sale_order_type_ux`, `sale_ux` |
| `OCA/dms` | `dms_auto_classification`, `dms_field_auto_classification`, `hr_dms_field` |
| `OCA/helpdesk` | `helpdesk_mgmt`, `helpdesk_mgmt_timesheet`, `helpdesk_motive` |
| `OCA/sign` | `sign_oca` |
| `OCA/timesheet` y `OCA/project` | `hr_timesheet_sheet`, `project_timesheet_time_control` |
| `OCA/account-*` y `OCA/credit-control` | `account_analytic_parent`, `account_financial_report`, `account_lock_to_date`, `account_invoice_overdue_reminder` |
| `OCA/reporting-engine` y `OCA/sale-workflow` | `report_xlsx`, `sale_order_type` |

## Integraciones

El código respalda estas conexiones. La configuración activa en cada ambiente está sin verificar.

| Integración | Sentido | Implementación | Configuración |
|---|---|---|---|
| DataReader | Saliente | `datareader_customer_receipts/utils/datareader_conn.py`: obtiene órdenes de pago para imputarlas a facturas | Parámetros `datareader_odoo.datareader_api_*` |
| Box | Saliente | `datareader_customer_receipts/utils/box.py`: descarga y adjunta archivos | Parámetros `datareader_odoo.box_*` |
| API de contactos, facturas e impuestos | Entrante | `account_partner_api/controllers/main.py`: consultas GET bajo `/api/odoo/`, limitadas a `res.partner`, `account.move` y `account.tax` | API keys en el modelo `api.key`, guardadas como hash SHA-256 |
| Datalogic | Saliente | `datalogic_connector/models/account_invoice.py`: envía comprobantes en XML | URL en el campo `url_key` de la compañía |
| Webservices de ARCA (ex AFIP) | Saliente | `ingadhoc/odoo-argentina-ce`, con ajustes en `l10n_ar_afip_ws_ARCA` y `l10n_ar_afipws_decode` | Propia de `l10n_ar_afipws` |

`datalogic_connector` llama al servicio con la verificación de certificado TLS desactivada (`verify=False`).

## Tareas programadas

| Addon | Tarea | Frecuencia definida en el código |
|---|---|---|
| `automation_oca` | Ejecutar actividades / Crear registros | 1 hora / 6 horas |
| `crm_sla_traceability` | Estado de SLA / Recordatorio de espera del cliente | 20 minutos / 1 hora |
| `custom_hr_holidays` | Asignaciones prescriptas / Días de vacaciones | 1 día / 1 día |
| `fix_subscription_cron` | Próxima factura o cierre / Versión configurable | 1 día / 2 minutos |
| `quoter` | Alerta de propuestas sin respuesta | 1 día |
| `timesheet_activity_management` | Reporte semanal de horas de gestión | Revisión diaria |

La frecuencia y el estado pueden haberse modificado en cada base.

## Ambientes y despliegue

| Ambiente | Rama | URL | Versión informada el 30/12/2026 |
|---|---|---|---|
| Producción | `15.0` | https://grupopgk.calyx-cloud.com.ar/ | `15.0-20250101` |
| Staging | `15.0_staging` | https://grupopgk-staging.calyx-cloud.com.ar/ | `15.0-20221216` |
| Test | `15.0_test` | https://grupopgk-test.calyx-cloud.com.ar/ | `15.0-20221216` |

- Los workflows de `.github/workflows/` se conectan por SSH, ejecutan `git pull` y reinician el contenedor. No ejecutan `git submodule update` ni actualizan módulos.
- Staging y test informan una compilación de Odoo anterior a la de producción. Una prueba en esos ambientes puede no reproducir el comportamiento de producción.

Diferencias respecto de `15.0` al 30/12/2026:

| Rama | Addons solo en esa rama | Addons solo en `15.0` | Submódulos |
|---|---|---|---|
| `15.0_staging` | `calyx_l10n_ar_import_services`, `helpdesk_motive_web`, `helpdesk_sige`, `project_management_report_calyx`, `project_management_report_pgk`, `purchase_payment_extension`, `quoter_project` | `fix_helpdesk_mgmt_timesheet`, `personal_pay_account`, `personal_reports`, `subscription_package_view_fix` | 5 adicionales y 30 en otro commit |
| `15.0_test` | `project_management_report_calyx`, `project_management_report_pgk` | `account_withholding_liquidity_fix`, `contacts_rrhh_filter` | `calyx-servicios/multi-company` en lugar de `ingadhoc/multi-company`; 2 en otro commit |

## Tests

20 de los 92 addons tienen tests, la mayoría en proyectos, horas y `quoter`. No hay un workflow que los ejecute.

## Documentación existente

- [Comprobantes del exterior en el TXT de compras](../calyx_l10n_ar_import_services/README.md)
- [Clasificación de documentos de empleados](../dms_employee_classification/README.md)
- [Complejidad automática del cotizador](../quoter/docs/complejidad_automatica/README.md)
- [Visibilidad de horas por rol](../pgk_project_hours_visibility/README.md)
- [Triage de UAT](../project_task_uat_triage/README.md)
- [Horas en mesa de ayuda](../timesheet_activity_management_helpdesk/README.md)

## Por verificar

- Addons instalados en cada ambiente, incluidos los cinco Enterprise.
- Integraciones y tareas programadas activas en cada ambiente.
- `addons_path` real de cada servidor: el `odoo.conf` del repo está incompleto.
