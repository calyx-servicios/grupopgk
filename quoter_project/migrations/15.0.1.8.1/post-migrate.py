# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Completa el Socio de los proyectos generados por el cotizador que lo tienen vacío:
el formulario de proyecto lo exige y sin él no funcionan sus botones."""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Project = env["project.project"].with_context(active_test=False)
    if "partner" not in Project._fields:
        return
    for project in Project.search(
        [("quoter_area_block_id", "!=", False), ("partner", "=", False)]
    ):
        order = project.quoter_area_block_id.order_id
        socio = ("partner" in order._fields and order.partner) or order.quoter_partner_id
        if socio:
            project.partner = socio
