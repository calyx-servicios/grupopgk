from odoo import api, fields, models


class HelpdeskTicket(models.Model):
    _inherit = "helpdesk.ticket"

    show_hour_classification = fields.Boolean(
        string="Mostrar tipo de hora y fecha de actividad",
        compute="_compute_show_hour_classification",
        default=lambda self: self.env[
            "account.analytic.line"
        ]._show_hour_classification(),
    )

    @api.depends("timesheet_ids.hour_classification_required")
    @api.depends_context("uid", "company")
    def _compute_show_hour_classification(self):
        for ticket in self:
            ticket.show_hour_classification = (
                ticket.timesheet_ids._show_hour_classification()
            )
