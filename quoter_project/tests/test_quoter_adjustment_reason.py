# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Motivo del ajuste en las solicitudes de horas de las tareas de un servicio."""

from odoo.exceptions import UserError
from odoo.tests import Form, tagged

from .test_quoter_hours_move import TestQuoterHoursMove


@tagged("post_install", "-at_install")
class TestQuoterAdjustmentReason(TestQuoterHoursMove):
    # Evita correr de nuevo los tests heredados.
    test_availability = None
    test_move_keeps_total_and_logs = None
    test_only_own_tasks = None
    test_not_from_finished_task = None
    test_not_more_than_unconsumed = None
    test_single_task_requests_additional_hours = None
    test_calyx_requests_unchanged = None

    def setUp(self):
        super().setUp()
        self.request = (
            self.env["project.task.hours.request"]
            .with_user(self.asistente)
            .create(
                {
                    "task_id": self.task_c.id,
                    "requested_hours": 3.0,
                    "reason": "El cliente mandó más comprobantes",
                }
            )
        )
        self.Request = self.env["project.task.hours.request"]

    def test_requester_sees_but_cannot_edit(self):
        request = self.request.with_user(self.asistente)
        self.assertTrue(request.quoter_task_request)
        self.assertFalse(request.quoter_can_classify)
        self.assertFalse(request.can_approve)
        with self.assertRaisesRegex(UserError, "Solo el PM"):
            request.write({"quoter_adjustment_reason": "pgk"})
        with self.assertRaisesRegex(UserError, "lo carga el PM"):
            self.Request.with_user(self.asistente).create(
                {
                    "task_id": self.task_c.id,
                    "requested_hours": 1.0,
                    "reason": "x",
                    "quoter_adjustment_reason": "client",
                }
            )
        # En el formulario el campo está y es de solo lectura para el solicitante.
        form = Form(request)
        self.assertTrue(form._get_modifier("quoter_adjustment_reason", "readonly"))
        # El solicitante sigue pudiendo corregir su justificación.
        request.write({"reason": "Más comprobantes de los previstos"})
        self.assertFalse(self.request.quoter_adjustment_reason)

    def test_pm_cannot_approve_without_reason(self):
        request = self.request.with_user(self.gerente)
        self.assertTrue(request.quoter_can_classify)
        self.assertTrue(request.can_approve)
        with self.assertRaisesRegex(UserError, "Motivo del ajuste"):
            request.action_approve()
        self.assertEqual(self.request.state, "pending")
        self.assertEqual(self.task_c.planned_hours, 10.0)
        form = Form(request)
        self.assertFalse(form._get_modifier("quoter_adjustment_reason", "readonly"))
        form.quoter_adjustment_reason = "pgk"
        form.save()
        request.action_approve()
        self.assertEqual(self.request.state, "approved")
        self.assertEqual(self.request.approved_by, self.gerente)
        self.assertEqual(self.task_c.planned_hours, 13.0)
        self.assertIn("Imputable a PGK", self.request.message_ids[0].body)
        # Resuelta, el motivo ya no cambia.
        with self.assertRaisesRegex(UserError, "ya no está Pendiente"):
            request.write({"quoter_adjustment_reason": "pgk"})

    def test_only_pm_resolves(self):
        # Contratos ya no aprueba las solicitudes de las tareas de un servicio.
        self.contratos.groups_id = [
            (4, self.env.ref("project.group_project_user").id)
        ]
        contratos = self.request.with_user(self.contratos)
        self.assertFalse(contratos.can_approve)
        with self.assertRaises(UserError):
            contratos.write({"quoter_adjustment_reason": "pgk"})
        with self.assertRaisesRegex(UserError, "Solo el PM"):
            contratos.action_approve()
        with self.assertRaises(UserError):
            contratos.action_reject()
        # El PM recibe el aviso de la solicitud.
        self.assertIn(self.gerente.partner_id, self.request.message_partner_ids)
        self.request.with_user(self.gerente).action_reject()
        self.assertEqual(self.request.state, "rejected")

    def test_reporting_fields(self):
        self.request.with_user(self.gerente).write({"quoter_adjustment_reason": "pgk"})
        self.request.with_user(self.gerente).action_approve()
        self.assertEqual(self.request.quoter_pm_id, self.gerente)
        groups = self.Request.read_group(
            [("project_id", "=", self.project.id), ("state", "=", "approved")],
            ["requested_hours"],
            ["project_id", "quoter_pm_id", "quoter_adjustment_reason", "approval_date:month"],
            lazy=False,
        )
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["quoter_adjustment_reason"], "pgk")
        self.assertEqual(groups[0]["requested_hours"], 3.0)
