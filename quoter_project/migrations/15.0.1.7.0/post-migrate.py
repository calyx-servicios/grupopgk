# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Completa en las solicitudes existentes de tareas de servicio la Tarea Padre,
las horas aprobadas y, si las aprobó el PM con motivo cargado, su aprobación."""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    requests = env["project.task.hours.request"].search(
        [("quoter_task_request", "=", True)]
    )
    for request in requests:
        vals = {
            "quoter_parent_task_id": request.task_id._quoter_service_parent().id,
        }
        if request.state == "approved":
            vals["quoter_approved_hours"] = request.requested_hours
            if request.quoter_adjustment_reason:
                vals["quoter_pm_approved_by"] = request.approved_by.id
                vals["quoter_pm_approval_date"] = request.approval_date
        request.with_context(hours_request_workflow=True).write(vals)
