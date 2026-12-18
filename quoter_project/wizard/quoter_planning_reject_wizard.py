# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import fields, models


class QuoterPlanningRejectWizard(models.TransientModel):
    _name = "quoter.planning.reject.wizard"
    _description = "Rechazo de la planificación de un servicio"

    task_id = fields.Many2one(
        comodel_name="project.task",
        string="Servicio",
        required=True,
        readonly=True,
        ondelete="cascade",
    )
    comment = fields.Text(
        string="Motivo",
        required=True,
        help="Por qué las horas planificadas no alcanzan. Le llega al PM como actividad.",
    )

    def action_confirm(self):
        self.ensure_one()
        self.task_id._quoter_planning_reject(self.comment)
        return {"type": "ir.actions.act_window_close"}
