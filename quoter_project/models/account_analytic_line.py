# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, api, models
from odoo.exceptions import ValidationError

from .project_task_fixed_role import FIXED_ROLES


class AccountAnalyticLine(models.Model):
    _inherit = "account.analytic.line"

    @api.constrains("task_id", "employee_id", "user_id")
    def _check_quoter_task_assignee(self):
        """En las tareas de un servicio (Tarea Padre y sus subtareas) y en las Ad Hoc,
        cada colaborador carga horas solo en las tareas que tiene asignadas: nadie
        consume las horas de un compañero. Las Ad Hoc, además, solo si están
        aprobadas. En las de un servicio, además, la planificación tiene que estar
        validada por el equipo."""
        for line in self.sudo().filtered("task_id"):
            task = line.task_id
            if task.quoter_is_adhoc and task.quoter_adhoc_state == "pending":
                raise ValidationError(
                    _(
                        "La tarea Ad Hoc «%s» está pendiente de aprobación del Socio: no "
                        "admite carga de horas hasta aprobarse."
                    )
                    % task.name
                )
            if task.quoter_is_adhoc and task.quoter_adhoc_state == "rejected":
                raise ValidationError(
                    _("La tarea Ad Hoc «%s» fue rechazada: no admite carga de horas.")
                    % task.name
                )
            parent = (
                task if task.quoter_is_service_parent else task._quoter_service_parent()
            )
            if not (task.quoter_is_adhoc or parent):
                continue
            if parent and parent.quoter_planning_state != "validated":
                raise ValidationError(
                    _(
                        "La planificación del servicio «%(service)s» todavía no fue "
                        "validada por el equipo%(state)s: no se pueden cargar horas "
                        "hasta que se valide."
                    )
                    % {
                        "service": parent.name,
                        "state": _(" (fue rechazada y la está ajustando el PM)")
                        if parent.quoter_planning_state == "rejected"
                        else "",
                    }
                )
            user = line.employee_id.user_id or line.user_id
            if user in task.user_ids:
                continue
            if task.quoter_fixed_role:
                message = _(
                    "Solo %(assigned)s puede cargar horas en la tarea fija de "
                    "%(role)s «%(task)s»."
                ) % {
                    "assigned": ", ".join(task.user_ids.mapped("name")),
                    "role": dict(FIXED_ROLES)[task.quoter_fixed_role],
                    "task": task.name,
                }
            elif task.quoter_is_service_parent or not task.user_ids:
                message = _(
                    "La tarea «%s» no tiene a nadie asignado: las horas se cargan en la "
                    "tarea que cada colaborador tiene asignada dentro del servicio."
                ) % task.name
            else:
                message = _(
                    "La tarea «%(task)s» está asignada a %(assigned)s. Solo puede cargar "
                    "horas en las tareas que tiene asignadas: las horas de un compañero "
                    "no se consumen."
                ) % {
                    "task": task.name,
                    "assigned": ", ".join(task.user_ids.mapped("name")),
                }
            if user:
                message = _("%(user)s: %(message)s") % {
                    "user": user.name,
                    "message": message,
                }
            raise ValidationError(message)
