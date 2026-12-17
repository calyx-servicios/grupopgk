# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3).
{
    "name": "Quoter - Proyectos por área",
    "summary": "Genera un proyecto por cada área de la cotización aceptada",
    "author": "Calyx Servicios S.A.",
    "website": "https://odoo.calyx-cloud.com.ar/",
    "license": "AGPL-3",
    "category": "Services/Project",
    "version": "15.0.1.2.0",
    "development_status": "Beta",
    "installable": True,
    "depends": [
        "quoter",
        "sale_timesheet",
    ],
    "data": [
        "views/sale_order_views.xml",
        "views/project_views.xml",
        "views/project_task_views.xml",
    ],
}
