# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Gerente Responsable por pestaña de área de la cotización."""

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("post_install", "-at_install")
class TestQuoterAreaManager(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Sin contexto, partner_identification_required (si está instalado) exige CUIT.
        cls.partner = (
            cls.env["res.partner"]
            .with_context(partner_identification_required_skip=True)
            .create({"name": "Cliente test gerente área"})
        )
        level = cls.env["quoter.complexity.level"].create({"name": "Test nivel gerente"})
        cls.group_a = cls.env["res.groups"].create({"name": "Test área A"})
        cls.group_b = cls.env["res.groups"].create({"name": "Test área B"})
        cls.area_a = cls._create_area("Test área A", level, cls.group_a)
        cls.area_b = cls._create_area("Test área B", level, cls.group_b)
        groups = "base.group_user,quoter.group_quoter_cotizador,quoter.group_quoter_manager"
        cls.gerente_a = new_test_user(cls.env, login="quoter_area_mgr_a", groups=groups)
        cls.gerente_b = new_test_user(cls.env, login="quoter_area_mgr_b", groups=groups)
        cls.gerente_a.groups_id = [(4, cls.group_a.id)]
        cls.gerente_b.groups_id = [(4, cls.group_b.id), (4, cls.group_a.id)]
        # Solo ve el área B: no ve la pestaña ni la etiqueta del área A.
        cls.gerente_c = new_test_user(cls.env, login="quoter_area_mgr_c", groups=groups)
        cls.gerente_c.groups_id = [(4, cls.group_b.id)]
        cls.aprobador = new_test_user(
            cls.env,
            login="quoter_area_mgr_aprobador",
            groups="base.group_user,quoter.group_quoter_aprobador",
        )

    @classmethod
    def _create_area(cls, name, level, group):
        area = cls.env["quoter.professional.area"].create(
            {
                "name": name,
                "hour_matrix_mode": "regular",
                "complexity_level_ids": [(6, 0, level.ids)],
                "group_id": group.id,
            }
        )
        # «Cerrado» habilita el área para cotizar; solo se escribe con superusuario.
        area.sudo().write({"cerrado": True})
        return area

    def _create_quotation(self, user):
        return (
            self.env["sale.order"]
            .with_user(user)
            .create(
                {
                    "partner_id": self.partner.id,
                    "is_quotation": True,
                    "quoter_q_competitors": "Ninguno",
                    "quoter_q_budget": "Sin info",
                    "quoter_q_current_payment": "N/A",
                    "quoter_q_notes": "Test gerente por área",
                    # Obligatorio si está instalado sale_order_date_issue.
                    **(
                        {"date_of_issue": fields.Datetime.now()}
                        if "date_of_issue" in self.env["sale.order"]._fields
                        else {}
                    ),
                }
            )
        )

    def _add_area(self, order, area, user):
        order.with_user(user).write({"quoter_area_ids": [(4, area.id)]})
        return order.quoter_area_block_ids.filtered(lambda b: b.area_id == area)

    def _set_state(self, order, state):
        # Preparación del caso: el superusuario puede fijar cualquier estado.
        order.sudo().with_context(quoter_workflow_transition=True).write(
            {"quoter_workflow_state": state}
        )

    def _assign_approver(self, order):
        order.sudo().write({"quoter_partner_id": self.aprobador.id})

    def test_block_defaults_to_creator(self):
        order = self._create_quotation(self.gerente_a)
        block = self._add_area(order, self.area_a, self.gerente_a)
        self.assertEqual(block.manager_id, self.gerente_a)

    def test_multiarea_each_tab_keeps_its_creator(self):
        order = self._create_quotation(self.gerente_a)
        block_a = self._add_area(order, self.area_a, self.gerente_a)
        block_b = self._add_area(order, self.area_b, self.gerente_b)
        self.assertEqual(block_a.manager_id, self.gerente_a)
        self.assertEqual(block_b.manager_id, self.gerente_b)
        self.assertEqual(order.quoter_area_manager_ids, self.gerente_a | self.gerente_b)
        found = self.env["sale.order"].search(
            [("quoter_area_manager_ids", "in", self.gerente_b.ids)]
        )
        self.assertIn(order, found)

    def test_creator_outside_area_group_leaves_manager_empty(self):
        order = self._create_quotation(self.gerente_a)
        block = self._add_area(order, self.area_b, self.gerente_a)
        self.assertFalse(block.manager_id)
        self.assertTrue(order.quoter_has_area_without_manager)
        found = self.env["sale.order"].search(
            [("quoter_has_area_without_manager", "=", True)]
        )
        self.assertIn(order, found)
        self._assign_approver(order)
        with self.assertRaises(ValidationError):
            order.with_user(self.gerente_a).action_quoter_submit_for_approval()

    def test_manager_editable_in_preparation_and_approval(self):
        order = self._create_quotation(self.gerente_a)
        block = self._add_area(order, self.area_a, self.gerente_a)
        block.with_user(self.gerente_a).write({"manager_id": self.gerente_b.id})
        self.assertEqual(block.manager_id, self.gerente_b)
        self._assign_approver(order)
        self._set_state(order, "en_aprobacion")
        self.assertTrue(block.with_user(self.aprobador).manager_editable)
        order.with_user(self.aprobador).write(
            {"quoter_area_block_ids": [(1, block.id, {"manager_id": self.gerente_a.id})]}
        )
        self.assertEqual(block.manager_id, self.gerente_a)

    def test_manager_locked_from_internal_approval(self):
        order = self._create_quotation(self.gerente_a)
        block = self._add_area(order, self.area_a, self.gerente_a)
        self._assign_approver(order)
        for state in ("aprobado_interno", "enviado_cliente", "aprobado_cliente"):
            with self.subTest(state=state):
                self._set_state(order, state)
                self.assertFalse(block.with_user(self.aprobador).manager_editable)
                with self.assertRaises(AccessError):
                    block.with_user(self.aprobador).write(
                        {"manager_id": self.gerente_b.id}
                    )
                self.assertEqual(block.manager_id, self.gerente_a)

    def _add_service(self, block):
        product = self.env["product.product"].create(
            {
                "name": "Servicio %s" % block.area_id.name,
                "detailed_type": "service",
                "quoter_area_id": block.area_id.id,
                **(
                    {"internal_code": "TQAM-%s" % block.area_id.id}
                    if "internal_code" in self.env["product.product"]._fields
                    else {}
                ),
            }
        )
        block.write(
            {"order_line_ids": [(0, 0, {"product_id": product.id, "order_id": block.order_id.id})]}
        )
        return block.order_line_ids

    def test_area_hidden_to_user_is_kept_when_adding_own(self):
        order = self._create_quotation(self.gerente_a)
        block_a = self._add_area(order, self.area_a, self.gerente_a)
        lines_a = self._add_service(block_a)
        self.assertTrue(lines_a)
        # El gerente C no ve el área A: su formulario la lee sin ella.
        read = order.with_user(self.gerente_c).read(["quoter_area_ids", "quoter_area_block_ids"])
        self.assertEqual(read[0]["quoter_area_ids"], [])
        self.assertEqual(read[0]["quoter_area_block_ids"], [])
        # Y guarda como lo hace el formulario: solo las áreas que ve.
        order.with_user(self.gerente_c).write({"quoter_area_ids": [(6, 0, self.area_b.ids)]})
        self.assertEqual(order.quoter_area_ids, self.area_a | self.area_b)
        self.assertTrue(block_a.exists())
        self.assertEqual(block_a.manager_id, self.gerente_a)
        self.assertEqual(lines_a.quoter_block_id, block_a)
        block_b = order.quoter_area_block_ids.filtered(lambda b: b.area_id == self.area_b)
        self.assertEqual(block_b.manager_id, self.gerente_c)
        self.assertFalse(
            order.message_ids.filtered(lambda m: "Áreas quitadas" in (m.body or ""))
        )
        # Sigue sin ver el área A: la visibilidad por grupo no cambia.
        read = order.with_user(self.gerente_c).read(["quoter_area_ids"])
        self.assertEqual(read[0]["quoter_area_ids"], self.area_b.ids)

    def test_user_removes_only_areas_he_sees(self):
        order = self._create_quotation(self.gerente_a)
        block_a = self._add_area(order, self.area_a, self.gerente_a)
        order.with_user(self.gerente_c).write({"quoter_area_ids": [(6, 0, self.area_b.ids)]})
        order.with_user(self.gerente_c).write({"quoter_area_ids": [(6, 0, [])]})
        self.assertEqual(order.quoter_area_ids, self.area_a)
        self.assertTrue(block_a.exists())
        self.assertEqual(order.quoter_area_block_ids, block_a)
        order.with_user(self.gerente_c).write({"quoter_area_ids": [(4, self.area_b.id)]})
        order.with_user(self.gerente_c).write({"quoter_area_ids": [(3, self.area_a.id)]})
        self.assertEqual(order.quoter_area_ids, self.area_a | self.area_b)
        order.with_user(self.gerente_c).write({"quoter_area_ids": [(5, 0, 0)]})
        self.assertEqual(order.quoter_area_ids, self.area_a)

    def test_user_seeing_both_areas_can_remove_any(self):
        order = self._create_quotation(self.gerente_a)
        self._add_area(order, self.area_a, self.gerente_a)
        self._add_area(order, self.area_b, self.gerente_b)
        order.with_user(self.gerente_b).write({"quoter_area_ids": [(6, 0, self.area_b.ids)]})
        self.assertEqual(order.quoter_area_ids, self.area_b)
        self.assertEqual(order.quoter_area_block_ids.area_id, self.area_b)

    def test_multi_order_write_keeps_hidden_areas_per_order(self):
        order_1 = self._create_quotation(self.gerente_a)
        order_2 = self._create_quotation(self.gerente_a)
        self._add_area(order_1, self.area_a, self.gerente_a)
        (order_1 | order_2).with_user(self.gerente_c).write(
            {"quoter_area_ids": [(6, 0, self.area_b.ids)]}
        )
        self.assertEqual(order_1.quoter_area_ids, self.area_a | self.area_b)
        self.assertEqual(order_2.quoter_area_ids, self.area_b)
