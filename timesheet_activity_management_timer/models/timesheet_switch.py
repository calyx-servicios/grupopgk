from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class HrTimesheetSwitch(models.TransientModel):
    _inherit = "hr.timesheet.switch"

    hour_type_id = fields.Many2one(
        "timesheet.hour.type",
        string="Tipo de hora",
        domain=[("active", "=", True)],
    )
    activity_date = fields.Date(
        string="Fecha de actividad",
        default=fields.Date.context_today,
    )
    hour_type_in_management_report = fields.Boolean(
        related="hour_type_id.include_in_management_report",
    )
    hour_classification_required = fields.Boolean(
        compute="_compute_hour_classification_required",
        default=lambda self: self._default_hour_classification_required(),
    )

    @api.model
    def _default_hour_classification_required(self):
        lines = self.env["account.analytic.line"]
        return lines._user_requires_hour_classification(
            self.env.user, lines._default_classification_project())

    @api.depends("analytic_line_id", "project_id")
    @api.depends_context("uid", "company")
    def _compute_hour_classification_required(self):
        lines = self.env["account.analytic.line"]
        for wizard in self:
            # Al reanudar se copia la línea de origen, con su empleado.
            employee = wizard.analytic_line_id.sudo().employee_id
            if employee:
                required = lines._classification_required_for(
                    employee.company_id, wizard.project_id)
            else:
                required = lines._user_requires_hour_classification(
                    self.env.user, wizard.project_id)
            wizard.hour_classification_required = required

    @api.constrains("date_time", "project_id", "hour_type_id", "activity_date")
    def _check_classification(self):
        for wizard in self:
            if wizard.hour_classification_required and (
                not wizard.hour_type_id or not wizard.activity_date
            ):
                raise ValidationError(_(
                    "Indique el tipo de hora y la fecha de actividad antes "
                    "de iniciar el temporizador."
                ))

    @api.onchange("date_time")
    def _onchange_date_time_activity_date(self):
        for wizard in self:
            if wizard.date_time:
                date_time = fields.Datetime.to_datetime(wizard.date_time)
                wizard.activity_date = fields.Datetime.context_timestamp(
                    wizard,
                    date_time,
                ).date()

    def _prepare_default_values(self, analytic_line):
        values = super()._prepare_default_values(analytic_line)
        values.update({
            "hour_classification_required": (
                analytic_line.hour_classification_required
            ),
            "hour_type_id": analytic_line.hour_type_id.id,
            "activity_date": analytic_line.activity_date,
        })
        return values

    def _prepare_copy_values(self, record):
        values = super()._prepare_copy_values(record)
        # Sin exigencia los campos están ocultos: no se copian valores que el
        # usuario no ve, como un tipo de hora ya archivado.
        required = record.hour_classification_required
        values.update({
            "hour_type_id": required and record.hour_type_id.id,
            "activity_date": required and record.activity_date,
        })
        return values
