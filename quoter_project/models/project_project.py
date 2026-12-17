# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import fields, models


class ProjectProject(models.Model):
    _inherit = "project.project"

    quoter_area_block_id = fields.Many2one(
        comodel_name="quoter.sale.order.area",
        string="Cotización por área",
        readonly=True,
        copy=False,
        index=True,
        ondelete="set null",
    )
    quoter_area_id = fields.Many2one(
        related="quoter_area_block_id.area_id",
        string="Área del cotizador",
        store=True,
    )
