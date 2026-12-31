# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Alerta a Contratos por propuestas enviadas al cliente sin respuesta."""

from datetime import timedelta

from odoo import fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("post_install", "-at_install")
class TestQuoterUnanswered(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = (
            cls.env["res.partner"]
            .with_context(partner_identification_required_skip=True)
            .create({"name": "Cliente test sin respuesta"})
        )
        level = cls.env["quoter.complexity.level"].create({"name": "Test nivel sin respuesta"})
        cls.area_group = cls.env["res.groups"].create({"name": "Test área sin respuesta"})
        cls.area = cls.env["quoter.professional.area"].create(
            {
                "name": "Test área sin respuesta",
                "hour_matrix_mode": "regular",
                "complexity_level_ids": [(6, 0, level.ids)],
                "group_id": cls.area_group.id,
            }
        )
        cls.area.sudo().write({"cerrado": True})
        cls.gerente = new_test_user(
            cls.env,
            login="quoter_sr_gerente",
            groups="base.group_user,quoter.group_quoter_cotizador,quoter.group_quoter_manager",
        )
        cls.gerente.groups_id = [(4, cls.area_group.id)]
        cls.socio = new_test_user(
            cls.env,
            login="quoter_sr_socio",
            groups="base.group_user,quoter.group_quoter_aprobador",
        )
        cls.contratos = new_test_user(
            cls.env,
            login="quoter_sr_contratos",
            groups="base.group_user,quoter.group_quoter_contratos",
        )
        cls.contratos_2 = new_test_user(
            cls.env,
            login="quoter_sr_contratos_2",
            groups="base.group_user,quoter.group_quoter_contratos",
        )
        cls.activity_type = cls.env.ref("quoter.mail_activity_type_quoter_unanswered")
        cls.env["ir.config_parameter"].sudo().set_param("quoter.unanswered_proposal_days", 30)

    def _sent_order(self):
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
        order.sudo().with_context(quoter_workflow_transition=True).write(
            {"quoter_workflow_state": "aprobado_interno"}
        )
        order.with_user(self.contratos).action_quoter_send_to_client()
        return order

    def _age(self, order, days):
        """Simula que la propuesta se envió hace ``days`` días."""
        order.sudo().with_context(quoter_workflow_transition=True).write(
            {"quoter_sent_to_client_date": fields.Datetime.now() - timedelta(days=days)}
        )

    def _alerts(self, order):
        return self.env["mail.activity"].search(
            [
                ("res_model", "=", "sale.order"),
                ("res_id", "=", order.id),
                ("activity_type_id", "=", self.activity_type.id),
            ]
        )

    def _run_cron(self):
        self.env["sale.order"]._cron_quoter_unanswered_proposals()

    def test_send_records_date_and_user(self):
        order = self._sent_order()
        self.assertTrue(order.quoter_sent_to_client_date)
        self.assertEqual(order.quoter_sent_to_client_user_id, self.contratos)
        self.assertEqual(order.quoter_days_in_sent_state, 0)
        self.assertFalse(order.quoter_unanswered_overdue)

    def test_days_in_sent_state(self):
        order = self._sent_order()
        self._age(order, 12)
        order.invalidate_cache()
        self.assertEqual(order.quoter_days_in_sent_state, 12)
        self.assertFalse(order.quoter_unanswered_overdue)
        self._age(order, 30)
        order.invalidate_cache()
        self.assertTrue(order.quoter_unanswered_overdue)
        overdue = self.env["sale.order"].search([("quoter_unanswered_overdue", "=", True)])
        self.assertIn(order, overdue)
        not_overdue = self.env["sale.order"].search([("quoter_unanswered_overdue", "=", False)])
        self.assertNotIn(order, not_overdue)

    def test_no_alert_before_deadline(self):
        order = self._sent_order()
        self._age(order, 29)
        self._run_cron()
        self.assertFalse(self._alerts(order))

    def test_alert_for_sender_once(self):
        order = self._sent_order()
        self._age(order, 31)
        self._run_cron()
        alerts = self._alerts(order)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts.user_id, self.contratos)
        self.assertIn("31", alerts.summary)
        self.assertTrue(order.quoter_unanswered_alert_date)
        # Correr otra vez no duplica la alerta.
        self._run_cron()
        self.assertEqual(len(self._alerts(order)), 1)

    def test_alert_repeats_after_new_period(self):
        order = self._sent_order()
        self._age(order, 31)
        self._run_cron()
        self._alerts(order).with_user(self.contratos).action_feedback(feedback="Llamé al cliente")
        self._run_cron()
        self.assertFalse(self._alerts(order), "Recién hecha: no vuelve a alertar enseguida.")
        order.sudo().with_context(quoter_workflow_transition=True).write(
            {"quoter_unanswered_alert_date": fields.Datetime.now() - timedelta(days=30)}
        )
        self._run_cron()
        self.assertEqual(len(self._alerts(order)), 1)

    def test_configurable_deadline(self):
        order = self._sent_order()
        self._age(order, 10)
        self.env["ir.config_parameter"].sudo().set_param("quoter.unanswered_proposal_days", 10)
        self._run_cron()
        self.assertEqual(len(self._alerts(order)), 1)

    def test_zero_disables_alert(self):
        order = self._sent_order()
        self._age(order, 400)
        self.env["ir.config_parameter"].sudo().set_param("quoter.unanswered_proposal_days", 0)
        self._run_cron()
        self.assertFalse(self._alerts(order))

    def test_fallback_to_contratos_when_sender_left(self):
        order = self._sent_order()
        self._age(order, 31)
        self.contratos.active = False
        self._run_cron()
        users = self._alerts(order).mapped("user_id")
        self.assertIn(self.contratos_2, users)
        self.assertNotIn(self.contratos, users)

    def test_client_answer_closes_alert(self):
        order = self._sent_order()
        self._age(order, 31)
        self._run_cron()
        self.assertTrue(self._alerts(order))
        order.with_user(self.contratos).action_quoter_client_approved()
        self.assertFalse(self._alerts(order))
        self.assertEqual(order.quoter_days_in_sent_state, 0)
