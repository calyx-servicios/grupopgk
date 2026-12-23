from odoo import _, api, models
from odoo.exceptions import UserError


class AccountAnalyticLine(models.Model):
    """Accept hierarchy timesheets on levels 3 and 4 within cascading caps."""

    _inherit = "account.analytic.line"

    def _get_configuration_roots(self, tasks):
        """Collect Configuraciones roots for the supplied tasks."""
        roots = self.env["project.task"]
        for task in tasks:
            roots |= task._get_configuration_root()
        return roots

    def _lock_configuration_roots(self, tasks):
        """Serialize cap checks across all branches of each root task."""
        roots = self._get_configuration_roots(tasks)
        if roots:
            self.env.cr.execute(
                "SELECT id FROM project_task WHERE id IN %s FOR UPDATE",
                [tuple(sorted(roots.ids))],
            )

    def _validate_configuration_caps(self):
        """Keep each charged task within the caps of levels 3, 2 and 1."""
        tasks = self.mapped("task_id").sudo().filtered("config_level")
        self._lock_configuration_roots(tasks)
        tasks._check_config_consumption()

    def _check_configuration_timesheet_targets(self, tasks):
        """Reject timesheets on levels 1 and 2, which only split caps."""
        blocked = tasks.sudo().filtered(
            lambda task: task.config_level in (1, 2)
        )
        if blocked:
            raise UserError(_(
                "En Configuraciones las horas se cargan en tareas de nivel 3 "
                "o 4. Los niveles 1 y 2 solo reparten topes."
            ))

    @api.model_create_multi
    def create(self, vals_list):
        """Validate hierarchy levels before accepting timesheet values."""
        tasks = self.env["project.task"].browse(
            [values["task_id"] for values in vals_list if values.get("task_id")]
        )
        self._check_configuration_timesheet_targets(tasks)
        self._lock_configuration_roots(tasks)
        lines = super().create(vals_list)
        lines._validate_configuration_caps()
        return lines

    def write(self, values):
        """Recheck hierarchy caps when task or duration changes."""
        if not {"task_id", "unit_amount"}.intersection(values):
            return super().write(values)
        tasks = self.mapped("task_id")
        if values.get("task_id"):
            tasks |= self.env["project.task"].browse(values["task_id"])
        self._check_configuration_timesheet_targets(tasks)
        self._lock_configuration_roots(tasks)
        result = super().write(values)
        self._validate_configuration_caps()
        return result
