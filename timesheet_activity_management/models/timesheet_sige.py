from odoo import api, fields, models


class TimesheetSige(models.Model):
    _inherit = "timesheet.sige"

    show_hour_classification = fields.Boolean(
        string="Mostrar tipo de hora y fecha de actividad",
        compute="_compute_show_hour_classification",
        compute_sudo=True,
        default=lambda self: self.env[
            "account.analytic.line"
        ]._user_requires_hour_classification(self.env.user),
    )

    @api.depends("employee_id")
    def _compute_show_hour_classification(self):
        for sheet in self:
            sheet.show_hour_classification = (
                sheet.employee_id.company_id.require_hour_classification
            )
