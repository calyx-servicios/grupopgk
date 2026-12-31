# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_compare


class QuoterAdhocTaskWizard(models.TransientModel):
    _name = "quoter.adhoc.task.wizard"
    _description = "Alta de tarea Ad Hoc"

    project_id = fields.Many2one(
        comodel_name="project.project",
        string="Proyecto",
        required=True,
        domain="[('quoter_area_block_id', '!=', False)]",
    )
    name = fields.Char(string="Tarea", required=True)
    description = fields.Html(string="Descripción", required=True)
    user_ids = fields.Many2many(comodel_name="res.users", string="Asignados")
    planned_hours = fields.Float(string="Horas estimadas", required=True)
    execution_date = fields.Date(string="Fecha de ejecución", required=True)
    stock_available = fields.Float(
        string="Stock disponible del proyecto", compute="_compute_stock"
    )
    exceeds_stock = fields.Boolean(compute="_compute_stock")

    @api.depends("project_id", "planned_hours")
    def _compute_stock(self):
        for wizard in self:
            available = (
                wizard.project_id._quoter_stock()["available"]
                if wizard.project_id
                else 0.0
            )
            wizard.stock_available = available
            wizard.exceeds_stock = bool(wizard.project_id) and (
                float_compare(wizard.planned_hours, available, precision_digits=2) > 0
            )

    def action_confirm(self):
        self.ensure_one()
        if float_compare(self.planned_hours, 0.0, precision_digits=2) <= 0:
            raise UserError(_("Cargue la estimación de horas de la tarea Ad Hoc."))
        task = self.env["project.task"]._quoter_create_adhoc(
            self.project_id,
            {
                "name": self.name,
                "description": self.description,
                "user_ids": [(6, 0, self.user_ids.ids)],
                "planned_hours": self.planned_hours,
                "quoter_execution_date": self.execution_date,
            },
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": "project.task",
            "res_id": task.id,
            "view_mode": "form",
            "target": "current",
        }
