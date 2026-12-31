# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Ramas del rechazo del cliente y edición de descuento/recargo restringida al Socio."""

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("post_install", "-at_install")
class TestQuoterRejectionBranch(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = (
            cls.env["res.partner"]
            .with_context(partner_identification_required_skip=True)
            .create({"name": "Cliente test ramas rechazo"})
        )
        level = cls.env["quoter.complexity.level"].create({"name": "Test nivel ramas"})
        cls.area_group = cls.env["res.groups"].create({"name": "Test área ramas"})
        cls.area = cls.env["quoter.professional.area"].create(
            {
                "name": "Test área ramas",
                "hour_matrix_mode": "regular",
                "complexity_level_ids": [(6, 0, level.ids)],
                "group_id": cls.area_group.id,
            }
        )
        cls.area.sudo().write({"cerrado": True})
        cls.gerente = new_test_user(
            cls.env,
            login="quoter_rb_gerente",
            groups="base.group_user,quoter.group_quoter_cotizador,quoter.group_quoter_manager",
        )
        cls.gerente.groups_id = [(4, cls.area_group.id)]
        cls.socio = new_test_user(
            cls.env,
            login="quoter_rb_socio",
            groups="base.group_user,quoter.group_quoter_aprobador",
        )
        cls.otro_socio = new_test_user(
            cls.env,
            login="quoter_rb_otro_socio",
            groups="base.group_user,quoter.group_quoter_aprobador",
        )
        cls.contratos = new_test_user(
            cls.env,
            login="quoter_rb_contratos",
            groups="base.group_user,quoter.group_quoter_contratos",
        )

    def _quotation(self):
        vals = {
            "partner_id": self.partner.id,
            "is_quotation": True,
            "quoter_q_competitors": "Ninguno",
            "quoter_q_budget": "Sin info",
            "quoter_q_current_payment": "N/A",
            "quoter_q_notes": "Test",
        }
        if "date_of_issue" in self.env["sale.order"]._fields:
            vals["date_of_issue"] = fields.Datetime.now()
        order = self.env["sale.order"].with_user(self.gerente).create(vals)
        order.write({"quoter_area_ids": [(4, self.area.id)]})
        order.sudo().write({"quoter_partner_id": self.socio.id})
        return order

    def _set_state(self, order, state):
        order.sudo().with_context(quoter_workflow_transition=True).write(
            {"quoter_workflow_state": state}
        )

    def _rejected(self):
        order = self._quotation()
        self._set_state(order, "rechazado_cliente")
        order.sudo().with_context(quoter_workflow_transition=True).write(
            {"quoter_rejection_reason": "Precio alto"}
        )
        return order

    def _branch(self, order, user, branch, reason="Motivo de la rama"):
        action = order.with_user(user).with_context(
            quoter_rejection_branch=branch
        ).action_quoter_open_rejection_branch_wizard()
        wizard = (
            self.env["quoter.rejection.branch.wizard"]
            .with_user(user)
            .with_context(action["context"])
            .create({"rejection_reason": reason} if reason is not None else {})
        )
        return wizard

    # --- Ramas --------------------------------------------------------------

    def test_branches_by_contratos_and_socio(self):
        for user, branch, state in (
            (self.contratos, "preparation", "en_preparacion"),
            (self.socio, "approval", "en_aprobacion"),
            (self.contratos, "archive", "archivada"),
            (self.socio, "archive", "archivada"),
        ):
            with self.subTest(user=user.login, branch=branch):
                order = self._rejected()
                self._branch(order, user, branch).action_confirm()
                self.assertEqual(order.quoter_workflow_state, state)
                self.assertEqual(order.quoter_rejection_reason, "Motivo de la rama")
                last = order.message_ids[:1]
                self.assertEqual(last.author_id, user.partner_id)
                self.assertIn("Rama del rechazo", last.body)

    def test_other_users_cannot_branch(self):
        order = self._rejected()
        for user in (self.gerente, self.otro_socio):
            with self.subTest(user=user.login):
                as_user = order.with_user(user)
                self.assertFalse(as_user.quoter_can_branch_rejection)
                with self.assertRaises(AccessError):
                    as_user.with_context(
                        quoter_rejection_branch="archive"
                    ).action_quoter_open_rejection_branch_wizard()
                with self.assertRaises(AccessError):
                    as_user._quoter_apply_rejection_branch("archive", "Motivo")
        self.assertTrue(order.with_user(self.contratos).quoter_can_branch_rejection)
        self.assertTrue(order.with_user(self.socio).quoter_can_branch_rejection)

    def test_reason_is_required(self):
        order = self._rejected()
        wizard = self._branch(order, self.contratos, "archive")
        self.assertEqual(
            self.env["quoter.rejection.branch.wizard"]
            .with_context(default_order_id=order.id)
            .default_get(["rejection_reason"])["rejection_reason"],
            "Precio alto",
        )
        wizard.rejection_reason = "   "
        with self.assertRaises(UserError):
            wizard.action_confirm()
        with self.assertRaises(UserError):
            order.with_user(self.socio)._quoter_apply_rejection_branch("archive", "")
        self.assertEqual(order.quoter_workflow_state, "rechazado_cliente")

    def test_branches_only_from_rejected(self):
        order = self._quotation()
        self._set_state(order, "enviado_cliente")
        with self.assertRaises(UserError):
            order.with_user(self.contratos)._quoter_apply_rejection_branch(
                "archive", "Motivo"
            )

    def test_archived_is_locked_and_hidden_from_active_filter(self):
        order = self._rejected()
        self._branch(order, self.contratos, "archive").action_confirm()
        with self.assertRaises(AccessError):
            order.with_user(self.contratos).write({"quoter_q_notes": "Edición"})
        with self.assertRaises(UserError):
            order.sudo().with_context(quoter_workflow_transition=True).with_user(
                self.contratos
            ).write({"quoter_workflow_state": "en_preparacion"})
        SaleOrder = self.env["sale.order"]
        active = SaleOrder.search(
            [("is_quotation", "=", True), ("quoter_workflow_state", "!=", "archivada")]
        )
        archived = SaleOrder.search([("quoter_workflow_state", "=", "archivada")])
        self.assertNotIn(order, active)
        self.assertIn(order, archived)
        self.assertEqual(order.with_user(self.gerente).read(["name"])[0]["id"], order.id)

    # --- Descuento / recargo -------------------------------------------------

    def test_only_socio_edits_discount_and_surcharge(self):
        order = self._quotation()
        block = order.quoter_area_block_ids
        for field_name in ("global_discount_amount", "global_surcharge_amount"):
            with self.subTest(state="en_preparacion", field=field_name):
                with self.assertRaises(UserError):  # AccessError hereda de UserError
                    block.with_user(self.gerente).write({field_name: 10.0})
        self._set_state(order, "en_aprobacion")
        for user in (self.gerente, self.otro_socio, self.contratos):
            with self.subTest(state="en_aprobacion", user=user.login):
                with self.assertRaises(UserError):  # AccessError hereda de UserError
                    block.with_user(user).write({"global_discount_amount": 10.0})
        self.assertFalse(order.with_user(self.gerente).quoter_workflow_can_edit_adjustments)
        block.with_user(self.socio).write(
            {"global_discount_amount": 10.0, "global_surcharge_amount": 5.0}
        )
        self.assertEqual(block.global_discount_amount, 10.0)
        self.assertEqual(block.global_surcharge_amount, 5.0)
        # Los permisos se calculan por usuario y no se guardan: se recalculan al cambiar.
        order.invalidate_cache()
        self.assertTrue(order.with_user(self.socio).quoter_workflow_can_edit_adjustments)
