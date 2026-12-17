# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import api, fields, models


class QuoterTaskHoursMoveWizard(models.TransientModel):
    _name = "quoter.task.hours.move.wizard"
    _description = "Mover horas entre tareas propias"

    source_task_id = fields.Many2one(
        comodel_name="project.task", string="Desde la tarea", required=True
    )
    source_planned_hours = fields.Float(
        related="source_task_id.planned_hours", string="Horas planificadas (origen)"
    )
    source_effective_hours = fields.Float(
        related="source_task_id.effective_hours", string="Horas consumidas (origen)"
    )
    allowed_target_ids = fields.Many2many(
        comodel_name="project.task", compute="_compute_allowed_target_ids"
    )
    target_task_id = fields.Many2one(
        comodel_name="project.task",
        string="Hacia la tarea",
        required=True,
        domain="[('id', 'in', allowed_target_ids)]",
    )
    target_planned_hours = fields.Float(
        related="target_task_id.planned_hours", string="Horas planificadas (destino)"
    )
    hours = fields.Float(string="Horas a mover", required=True)
    is_pm = fields.Boolean(compute="_compute_allowed_target_ids")

    @api.depends("source_task_id")
    def _compute_allowed_target_ids(self):
        for wizard in self:
            source = wizard.source_task_id
            wizard.allowed_target_ids = (
                source._quoter_move_candidates() if source else False
            )
            wizard.is_pm = bool(source) and source._quoter_user_is_pm(source.project_id)

    def action_confirm(self):
        self.ensure_one()
        self.env["project.task"]._quoter_move_hours(
            self.source_task_id, self.target_task_id, self.hours
        )
        return {"type": "ir.actions.act_window_close"}


class ProjectTaskHoursRequestWizard(models.TransientModel):
    _inherit = "project.task.hours.request.wizard"

    quoter_service_task = fields.Boolean(compute="_compute_quoter_service_task")
    quoter_task_planned_hours = fields.Float(
        related="task_id.planned_hours", string="Horas planificadas actuales"
    )

    @api.depends("task_id")
    def _compute_quoter_service_task(self):
        for wizard in self:
            task = wizard.task_id
            wizard.quoter_service_task = bool(
                task and task._quoter_service_parent() and not task.quoter_is_service_parent
            )
