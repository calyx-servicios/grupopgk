from odoo import api, fields, models


class TimesheetReclassifyLine(models.Model):
    _inherit = "timesheet.reclassify.line"

    hour_type_id = fields.Many2one(
        "timesheet.hour.type",
        string="Tipo de hora",
        ondelete="restrict",
    )
    activity_date = fields.Date(string="Fecha de actividad")
    hour_classification_required = fields.Boolean(
        string="Exige tipo de hora y fecha de actividad",
        compute="_compute_hour_classification_required",
        compute_sudo=True,
    )

    @api.depends("project_id", "reclassify_id")
    def _compute_hour_classification_required(self):
        analytic_lines = self.env["account.analytic.line"]
        for line in self:
            line.hour_classification_required = (
                analytic_lines._classification_required_for(
                    line.reclassify_id.ticket_id.employee_id.company_id,
                    line.project_id,
                )
            )


class TimesheetReclassify(models.Model):
    _inherit = "timesheet.reclassify"

    show_hour_classification = fields.Boolean(
        string="Mostrar tipo de hora y fecha de actividad",
        compute="_compute_show_hour_classification",
        compute_sudo=True,
    )

    @api.depends("line_ids.hour_classification_required")
    def _compute_show_hour_classification(self):
        for request in self:
            request.show_hour_classification = any(
                request.line_ids.mapped("hour_classification_required")
            )

    def _process_done(self):
        self = self.sudo()
        analytic_lines = self.env["account.analytic.line"]
        for request in self:
            for line in request.line_ids:
                # Sin exigencia, las líneas existentes conservan sus datos.
                classification = {
                    "hour_type_id": line.hour_type_id.id,
                    "activity_date": line.activity_date,
                } if line.hour_classification_required else {}
                if line.analytic_line:
                    if line.unit_amount_reclassify:
                        line.analytic_line.write({
                            "unit_amount": line.unit_amount_reclassify,
                            **classification,
                        })
                    else:
                        line.analytic_line.unlink()
                elif line.unit_amount_reclassify:
                    new_line = analytic_lines.create({
                        "timesheet_id": request.ticket_id.id,
                        "project_id": line.project_id.id,
                        "unit_amount": line.unit_amount_reclassify,
                        "user_id": request.user_id.id if request.user_id else False,
                        "employee_id": (
                            request.user_id.employee_id.id
                            if request.user_id and request.user_id.employee_id
                            else False
                        ),
                        "name": line.name,
                        **classification,
                    })
                    line.analytic_line = new_line.id
