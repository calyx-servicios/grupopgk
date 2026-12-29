from odoo import api, fields, models


class TimesheetSige(models.Model):
    _inherit = "timesheet.sige"

    show_hour_classification = fields.Boolean(
        string="Mostrar tipo de hora y fecha de actividad",
        compute="_compute_show_hour_classification",
        compute_sudo=True,
    )

    @api.depends("timesheet_ids.hour_classification_required")
    def _compute_show_hour_classification(self):
        for sheet in self:
            sheet.show_hour_classification = any(
                sheet.timesheet_ids.mapped("hour_classification_required")
            )
