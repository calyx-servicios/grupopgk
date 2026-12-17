# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Ajustes imputables al cliente: aprobación del PM y después aprobación comercial."""

from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_quoter_adjustment_reason import TestQuoterAdjustmentReason


@tagged("post_install", "-at_install")
class TestQuoterCommercialApproval(TestQuoterAdjustmentReason):
    # Evita correr de nuevo los tests heredados.
    test_requester_sees_but_cannot_edit = None
    test_pm_cannot_approve_without_reason = None
    test_only_pm_resolves = None
    test_reporting_fields = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contratos.groups_id = [(4, cls.env.ref("project.group_project_user").id)]

    def _pm_approve(self, reason, request=None):
        request = (request or self.request).with_user(self.gerente)
        request.write({"quoter_adjustment_reason": reason})
        request.action_approve()
        return request

    def _commercial_approve(self, hours, request=None):
        request = (request or self.request).with_user(self.contratos)
        action = request.action_approve()
        self.assertEqual(action["res_model"], "quoter.hours.request.commercial.wizard")
        self.assertEqual(action["context"]["default_approved_hours"], request.requested_hours)
        wizard = (
            self.env[action["res_model"]]
            .with_user(self.contratos)
            .with_context(action["context"])
            .create({"approved_hours": hours, "note": "Acordado con el cliente"})
        )
        return wizard.action_confirm()

    def test_pgk_only_pm(self):
        self._pm_approve("pgk")
        self.assertEqual(self.request.state, "approved")
        self.assertEqual(self.task_c.planned_hours, 13.0)
        self.assertEqual(self.request.quoter_approved_hours, 3.0)
        self.assertEqual(self.request.quoter_pm_approved_by, self.gerente)
        self.assertTrue(self.request.quoter_pm_approval_date)
        self.assertFalse(self.request.quoter_commercial_approved_by)
        self.assertEqual(self.parent.quoter_client_hours, 0.0)

    def test_client_waits_for_commercial(self):
        free = self.parent.quoter_available_hours
        self._pm_approve("client")
        self.assertEqual(self.request.state, "commercial")
        self.assertEqual(self.task_c.planned_hours, 10.0)
        self.assertEqual(self.request.quoter_pm_approved_by, self.gerente)
        self.assertFalse(self.request.approved_by)
        self.assertIn(self.contratos.partner_id, self.request.message_partner_ids)
        # El PM ya no lo resuelve, ni el solicitante; el motivo queda fijo.
        self.assertFalse(self.request.with_user(self.gerente).can_approve)
        with self.assertRaises(UserError):
            self.request.with_user(self.gerente).action_approve()
        with self.assertRaises(UserError):
            self.request.with_user(self.gerente).write({"quoter_adjustment_reason": "pgk"})
        with self.assertRaises(UserError):
            self.request.with_user(self.asistente).action_cancel()
        # Contratos aprueba menos horas que las pedidas.
        self.assertTrue(self.request.with_user(self.contratos).can_approve)
        self._commercial_approve(2.0)
        self.assertEqual(self.request.state, "approved")
        self.assertEqual(self.request.quoter_approved_hours, 2.0)
        self.assertEqual(self.task_c.planned_hours, 12.0)
        self.assertEqual(self.request.quoter_commercial_approved_by, self.contratos)
        self.assertTrue(self.request.quoter_commercial_approval_date)
        self.assertEqual(self.request.quoter_pm_approved_by, self.gerente)
        self.assertEqual(self.request.approved_by, self.contratos)
        # Las horas se suman a lo pactado: lo libre del servicio no se consume.
        self.assertEqual(self.parent.quoter_client_hours, 2.0)
        self.assertEqual(self.parent.quoter_hours_cap, 102.0)
        self.assertEqual(self.parent.quoter_available_hours, free)
        self.assertEqual(self.parent.quoter_sold_hours, 100.0)
        bodies = " ".join(self.request.message_ids.mapped("body"))
        self.assertIn("2:00 h de 3:00 h pedidas", bodies)
        self.assertIn("Acordado con el cliente", bodies)

    def test_client_above_unplanned_hours(self):
        # 20 h libres en la Tarea Padre; el cliente pide 30.
        big = self.Request.with_user(self.asistente).create(
            {"task_id": self.task_c.id, "requested_hours": 30.0, "reason": "Alcance nuevo"}
        )
        self._pm_approve("client", big)
        self._commercial_approve(25.0, big)
        self.assertEqual(self.task_c.planned_hours, 35.0)
        self.assertEqual(self.parent.quoter_hours_cap, 125.0)

    def test_commercial_limits_and_reject(self):
        self._pm_approve("client")
        with self.assertRaisesRegex(UserError, "más horas que las pedidas"):
            self._commercial_approve(4.0)
        with self.assertRaisesRegex(UserError, "mayores a cero"):
            self._commercial_approve(0.0)
        with self.assertRaisesRegex(UserError, "perfil Contratos"):
            self.request.with_user(self.gerente)._quoter_commercial_approve(1.0)
        self.request.with_user(self.contratos).action_reject()
        self.assertEqual(self.request.state, "rejected")
        self.assertEqual(self.request.approved_by, self.contratos)
        self.assertEqual(self.request.quoter_pm_approved_by, self.gerente)
        self.assertEqual(self.task_c.planned_hours, 10.0)
        self.assertEqual(self.parent.quoter_client_hours, 0.0)
