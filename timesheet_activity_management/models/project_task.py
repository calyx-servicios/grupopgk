from odoo import api, fields, models


class ProjectTask(models.Model):
    _inherit = "project.task"

    show_hour_classification = fields.Boolean(
        string="Mostrar tipo de hora y fecha de actividad",
        compute="_compute_show_hour_classification",
        default=lambda self: self._default_show_hour_classification(),
    )

    @api.model
    def _default_show_hour_classification(self):
        lines = self.env["account.analytic.line"]
        return lines._show_hour_classification(
            lines._default_classification_project())

    @api.depends("project_id", "timesheet_ids.hour_classification_required")
    @api.depends_context("uid", "company")
    def _compute_show_hour_classification(self):
        for task in self:
            task.show_hour_classification = (
                task.timesheet_ids._show_hour_classification(
                    task.project_id)
            )
