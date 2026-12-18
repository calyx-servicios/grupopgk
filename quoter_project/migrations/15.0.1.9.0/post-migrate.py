# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Estado de la planificación en las Tareas Padre que ya existían.

Los servicios que ya tienen horas cargadas siguen en curso: quedan validados para
no frenar el trabajo. El resto queda pendiente de validación del equipo.
"""

import logging

from odoo import SUPERUSER_ID, api, fields

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {"quoter_planning_workflow": True})
    Task = env["project.task"].with_context(active_test=False)
    parents = Task.search(
        [("quoter_is_service_parent", "=", True), ("quoter_planning_state", "=", False)]
    )
    Line = env["account.analytic.line"]
    validated = pending = 0
    for parent in parents:
        has_hours = Line.search_count([("task_id", "child_of", parent.id)])
        if has_hours:
            parent.write(
                {
                    "quoter_planning_state": "validated",
                    "quoter_planning_validated_date": fields.Datetime.now(),
                }
            )
            parent.message_post(
                body="Planificación dada por validada al instalar la validación: el "
                "servicio ya tenía horas cargadas."
            )
            validated += 1
        else:
            parent.write({"quoter_planning_state": "pending"})
            pending += 1
    _logger.info(
        "Planificación de Tareas Padre: %s validadas (con horas), %s pendientes.",
        validated,
        pending,
    )
