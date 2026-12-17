# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, api, models
from odoo.exceptions import ValidationError

from .project_task_fixed_role import FIXED_ROLES


class AccountAnalyticLine(models.Model):
    _inherit = "account.analytic.line"

    @api.constrains("task_id", "employee_id", "user_id")
    def _check_quoter_task_assignee(self):
        """En las tareas de un servicio (Tarea Padre y sus subtareas) cada colaborador
        carga horas solo en las tareas que tiene asignadas: nadie consume las horas
        de un compañero."""
        for line in self.sudo().filtered("task_id"):
            task = line.task_id
            if not (task.quoter_is_service_parent or task._quoter_service_parent()):
                continue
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
