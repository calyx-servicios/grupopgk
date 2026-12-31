# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, fields, models


class QuoterHoursRequestCommercialWizard(models.TransientModel):
    _name = "quoter.hours.request.commercial.wizard"
    _description = "Aprobación comercial de un ajuste de horas"

    request_id = fields.Many2one(
        comodel_name="project.task.hours.request",
        string="Solicitud",
        required=True,
        readonly=True,
        ondelete="cascade",
    )
    task_id = fields.Many2one(related="request_id.task_id")
    requested_hours = fields.Float(related="request_id.requested_hours")
    reason = fields.Text(related="request_id.reason")
    pm_approved_by = fields.Many2one(related="request_id.quoter_pm_approved_by")
    approved_hours = fields.Float(string="Horas a aprobar", required=True)
    note = fields.Text(string="Comentario")

    def action_confirm(self):
        self.ensure_one()
        request = self.request_id
        request._quoter_commercial_approve(self.approved_hours)
        if self.note:
            request.message_post(
                body=_("Comentario de la aprobación comercial: %s") % self.note
            )
        return {"type": "ir.actions.act_window_close"}
