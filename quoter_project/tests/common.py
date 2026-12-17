# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import fields
from odoo.tests.common import TransactionCase, new_test_user


class QuoterProjectCommon(TransactionCase):
    """Datos comunes: dos áreas con dos servicios cada una y los perfiles."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = (
            cls.env["res.partner"]
            .with_context(partner_identification_required_skip=True)
            .create({"name": "Cliente proyectos por área"})
        )
        level = cls.env["quoter.complexity.level"].create({"name": "Test nivel proyectos"})
        cls.areas = {}
        cls.products = {}
        groups = cls.env["res.groups"]
        for code in ("Impuestos", "Liquidaciones"):
            group = cls.env["res.groups"].create({"name": "Test área %s" % code})
            groups |= group
            area = cls.env["quoter.professional.area"].create(
                {
                    "name": code,
                    "hour_matrix_mode": "regular",
                    "complexity_level_ids": [(6, 0, level.ids)],
                    "group_id": group.id,
                }
            )
            area.sudo().write({"cerrado": True})
            cls.areas[code] = area
            cls.products[code] = cls.env["product.product"].create(
                [
                    {
                        "name": "%s servicio %s" % (code, n),
                        "default_code": "T-%s-%s" % (code[:3].upper(), n),
                        # Código interno fijo: la secuencia de la base puede chocar
                        # con códigos ya usados.
                        **(
                            {"internal_code": "TQP-%s-%s" % (code[:3].upper(), n)}
                            if "internal_code" in cls.env["product.product"]._fields
                            else {}
                        ),
                        "detailed_type": "service",
                        "quoter_area_id": area.id,
                    }
                    for n in (1, 2)
                ]
            )
        cls.gerente = new_test_user(
            cls.env,
            login="quoter_prj_gerente",
            groups="base.group_user,quoter.group_quoter_cotizador,quoter.group_quoter_manager",
        )
        cls.gerente.groups_id = [(4, g.id) for g in groups]
        cls.gerente_liq = new_test_user(
            cls.env,
            login="quoter_prj_gerente_liq",
            groups="base.group_user,quoter.group_quoter_cotizador,quoter.group_quoter_manager",
        )
        cls.gerente_liq.groups_id = [(4, cls.areas["Liquidaciones"].group_id.id)]
        cls.socio = new_test_user(
            cls.env,
            login="quoter_prj_socio",
            groups="base.group_user,quoter.group_quoter_aprobador",
        )
        cls.contratos = new_test_user(
            cls.env,
            login="quoter_prj_contratos",
            groups="base.group_user,quoter.group_quoter_contratos",
        )

    def _quotation(self, area_products):
        """Cotización En Elaboración con los productos indicados por área."""
        vals = {
            "partner_id": self.partner.id,
            "is_quotation": True,
            "quoter_partner_id": self.socio.id,
            "quoter_q_competitors": "Ninguno",
            "quoter_q_budget": "Sin info",
            "quoter_q_current_payment": "N/A",
            "quoter_q_notes": "Test",
        }
        if "date_of_issue" in self.env["sale.order"]._fields:
            vals["date_of_issue"] = fields.Datetime.now()
        order = self.env["sale.order"].with_user(self.gerente).create(vals)
        areas = self.env["quoter.professional.area"]
        for code in area_products:
            areas |= self.areas[code]
        order.write({"quoter_area_ids": [(6, 0, areas.ids)]})
        for block in order.quoter_area_block_ids:
            for product in area_products[block.area_id.name]:
                block.write(
                    {"order_line_ids": [(0, 0, {"product_id": product.id, "order_id": order.id})]}
                )
        return order

    def _accept(self, order):
        order.sudo().with_context(quoter_workflow_transition=True).write(
            {"quoter_workflow_state": "enviado_cliente"}
        )
        order.with_user(self.contratos).action_quoter_client_approved()
        return order.sudo()

    def _projects(self, order):
        return order.sudo().quoter_area_block_ids.mapped("project_id")

    def _services(self, project):
        return project.task_ids.mapped("sale_line_id.product_id")
