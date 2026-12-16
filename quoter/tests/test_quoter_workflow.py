# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Estados de la propuesta: transiciones permitidas, permisos por perfil y chatter."""

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("post_install", "-at_install")
class TestQuoterWorkflow(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Sin contexto, partner_identification_required (si está instalado) exige CUIT.
        cls.partner = (
            cls.env["res.partner"]
            .with_context(partner_identification_required_skip=True)
            .create({"name": "Cliente test workflow"})
        )
        cls.cotizador_user = new_test_user(
            cls.env,
            login="quoter_wf_cotizador",
            groups="base.group_user,quoter.group_quoter_cotizador",
        )
        cls.socio = new_test_user(
            cls.env,
            login="quoter_wf_socio",
            groups="base.group_user,quoter.group_quoter_aprobador",
        )
        cls.otro_aprobador = new_test_user(
            cls.env,
            login="quoter_wf_otro_aprobador",
            groups="base.group_user,quoter.group_quoter_aprobador",
        )
        cls.contratos = new_test_user(
            cls.env,
            login="quoter_wf_contratos",
            groups="base.group_user,quoter.group_quoter_contratos",
        )

    def _create_quotation(self, user=None, **extra):
        env = self.env(user=user) if user else self.env
        vals = {
            "partner_id": self.partner.id,
            "is_quotation": True,
            "quoter_q_competitors": "Ninguno",
            "quoter_q_budget": "Sin info",
            "quoter_q_current_payment": "N/A",
            "quoter_q_notes": "Test",
        }
        # Obligatorio si está instalado sale_order_date_issue.
        if "date_of_issue" in env["sale.order"]._fields:
            vals["date_of_issue"] = fields.Datetime.now()
        vals.update(extra)
        return env["sale.order"].create(vals)

    def _quotation_with_socio(self):
        order = self._create_quotation(user=self.cotizador_user)
        order.sudo().write({"quoter_partner_id": self.socio.id})
        return order

    def _as(self, order, user):
        return order.with_user(user)

    def _set_state(self, order, state):
        # Preparación del caso: el superusuario puede fijar cualquier estado.
        order.sudo().with_context(quoter_workflow_transition=True).write(
            {"quoter_workflow_state": state}
        )

    # --- Edición por estado -------------------------------------------------

    def test_cotizador_can_write_in_preparation(self):
        order = self._create_quotation(user=self.cotizador_user)
        self.assertEqual(order.quoter_workflow_state, "en_preparacion")
        order.write({"quoter_q_notes": "Actualizado en elaboración"})
        self.assertEqual(order.quoter_q_notes, "Actualizado en elaboración")

    def test_cotizador_cannot_write_outside_preparation(self):
        order = self._quotation_with_socio()
        order.action_quoter_submit_for_approval()
        with self.assertRaises(AccessError):
            order.write({"quoter_q_notes": "Intento fuera de elaboración"})

    def test_nobody_edits_from_internal_approval(self):
        order = self._quotation_with_socio()
        for state in ("aprobado_interno", "enviado_cliente", "aprobado_cliente"):
            self._set_state(order, state)
            for user in (self.cotizador_user, self.socio, self.contratos):
                with self.subTest(state=state, user=user.login):
                    with self.assertRaises(AccessError):
                        self._as(order, user).write({"quoter_q_notes": "Edición"})

    # --- Transiciones -------------------------------------------------------

    def test_full_happy_path_and_chatter(self):
        order = self._quotation_with_socio()
        messages_before = order.message_ids
        self._as(order, self.cotizador_user).action_quoter_submit_for_approval()
        self.assertEqual(order.quoter_workflow_state, "en_aprobacion")
        self._as(order, self.socio).action_quoter_internal_approve()
        self.assertEqual(order.quoter_workflow_state, "aprobado_interno")
        self._as(order, self.contratos).action_quoter_send_to_client()
        self.assertEqual(order.quoter_workflow_state, "enviado_cliente")
        self._as(order, self.contratos).action_quoter_client_approved()
        self.assertEqual(order.quoter_workflow_state, "aprobado_cliente")

        state_msgs = (order.message_ids - messages_before).filtered(
            lambda m: "Estado de cotización" in (m.body or "")
        )
        self.assertEqual(len(state_msgs), 4)
        self.assertEqual(
            set(state_msgs.mapped("author_id")),
            {self.cotizador_user.partner_id, self.socio.partner_id, self.contratos.partner_id},
        )
        self.assertTrue(all(state_msgs.mapped("date")))

    def test_socio_returns_to_preparation_with_reason(self):
        order = self._quotation_with_socio()
        order.action_quoter_submit_for_approval()
        action = self._as(order, self.socio).action_quoter_open_reject_wizard()
        self.assertEqual(action["context"]["default_reject_mode"], "internal")
        wizard = (
            self.env["quoter.rejection.wizard"]
            .with_user(self.socio)
            .create(
                {
                    "order_id": order.id,
                    "reject_mode": "internal",
                    "rejection_reason": "Faltan horas de gestión",
                }
            )
        )
        wizard.action_confirm()
        self.assertEqual(order.quoter_workflow_state, "en_preparacion")
        self.assertEqual(order.quoter_rejection_reason, "Faltan horas de gestión")

    def test_contratos_registers_client_rejection(self):
        order = self._quotation_with_socio()
        self._set_state(order, "enviado_cliente")
        wizard = (
            self.env["quoter.rejection.wizard"]
            .with_user(self.contratos)
            .create(
                {
                    "order_id": order.id,
                    "reject_mode": "client",
                    "rejection_reason": "Precio",
                }
            )
        )
        wizard.action_confirm()
        self.assertEqual(order.quoter_workflow_state, "rechazado_cliente")

    def test_state_cannot_be_written_directly(self):
        order = self._create_quotation(user=self.cotizador_user)
        with self.assertRaises(AccessError):
            order.write({"quoter_workflow_state": "aprobado_cliente"})
        self.assertEqual(order.quoter_workflow_state, "en_preparacion")

    def test_states_cannot_be_skipped(self):
        order = self._create_quotation(user=self.cotizador_user)
        with self.assertRaises(UserError):
            order.with_context(quoter_workflow_transition=True).write(
                {"quoter_workflow_state": "enviado_cliente"}
            )
        self._set_state(order, "aprobado_cliente")
        with self.assertRaises(UserError):
            order.with_user(self.contratos).with_context(
                quoter_workflow_transition=True
            ).write({"quoter_workflow_state": "en_preparacion"})

    def test_new_quotation_always_starts_in_preparation(self):
        order = self._create_quotation(
            user=self.cotizador_user, quoter_workflow_state="aprobado_cliente"
        )
        self.assertEqual(order.quoter_workflow_state, "en_preparacion")

    # --- Permisos por perfil ------------------------------------------------

    def test_submit_requires_socio_with_approver_profile(self):
        order = self._create_quotation(user=self.cotizador_user)
        with self.assertRaises(UserError):
            order.action_quoter_submit_for_approval()
        socio_sin_aprobador = new_test_user(
            self.env,
            login="quoter_wf_socio_sin_aprobador",
            groups="base.group_user,quoter.group_quoter_partner",
        )
        order.sudo().write({"quoter_partner_id": socio_sin_aprobador.id})
        with self.assertRaises(UserError):
            order.action_quoter_submit_for_approval()
        self.assertEqual(order.quoter_workflow_state, "en_preparacion")

    def test_only_assigned_socio_approves_or_returns(self):
        order = self._quotation_with_socio()
        order.action_quoter_submit_for_approval()
        other = self._as(order, self.otro_aprobador)
        self.assertFalse(other.quoter_can_approve_or_return)
        with self.assertRaises(AccessError):
            other.action_quoter_internal_approve()
        with self.assertRaises(AccessError):
            other.action_quoter_open_reject_wizard()
        self.assertTrue(self._as(order, self.socio).quoter_can_approve_or_return)

    def test_only_contratos_registers_client_answer(self):
        order = self._quotation_with_socio()
        self._set_state(order, "enviado_cliente")
        for user in (self.cotizador_user, self.socio):
            with self.subTest(user=user.login):
                as_user = self._as(order, user)
                self.assertFalse(as_user.quoter_can_register_client_answer)
                with self.assertRaises(AccessError):
                    as_user.action_quoter_client_approved()
                with self.assertRaises(AccessError):
                    as_user.action_quoter_open_reject_wizard()
        self.assertTrue(self._as(order, self.contratos).quoter_can_register_client_answer)

    def test_button_flags_follow_state_and_profile(self):
        order = self._quotation_with_socio()
        expected = {
            "en_preparacion": {self.cotizador_user: "quoter_can_submit_for_approval"},
            "en_aprobacion": {self.socio: "quoter_can_approve_or_return"},
            "aprobado_interno": {self.contratos: "quoter_can_send_to_client"},
            "enviado_cliente": {self.contratos: "quoter_can_register_client_answer"},
            "rechazado_cliente": {
                self.socio: "quoter_can_branch_rejection",
                self.contratos: "quoter_can_branch_rejection",
            },
            "archivada": {},
            "aprobado_cliente": {},
        }
        flags = (
            "quoter_can_submit_for_approval",
            "quoter_can_approve_or_return",
            "quoter_can_send_to_client",
            "quoter_can_register_client_answer",
            "quoter_can_branch_rejection",
        )
        for state, allowed in expected.items():
            self._set_state(order, state)
            for user in (self.cotizador_user, self.socio, self.otro_aprobador, self.contratos):
                as_user = self._as(order, user)
                as_user.invalidate_cache()
                for flag in flags:
                    with self.subTest(state=state, user=user.login, flag=flag):
                        self.assertEqual(as_user[flag], allowed.get(user) == flag)
