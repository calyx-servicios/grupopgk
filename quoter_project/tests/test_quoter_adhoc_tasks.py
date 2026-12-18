# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Tareas Ad Hoc: alta por el PM, control contra el stock de horas del proyecto y
aprobación del Socio cuando lo exceden."""

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .test_quoter_hours_move import TEAM_GROUPS, TestQuoterHoursMove


@tagged("post_install", "-at_install")
class TestQuoterAdhocTasks(TestQuoterHoursMove):
    # Evita correr de nuevo los tests heredados.
    test_availability = None
    test_move_keeps_total_and_logs = None
    test_only_own_tasks = None
    test_not_from_finished_task = None
    test_not_more_than_unconsumed = None
    test_single_task_requests_additional_hours = None
    test_calyx_requests_unchanged = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.socio.groups_id = [
            (4, cls.env.ref(xmlid).id) for xmlid in TEAM_GROUPS.split(",")
        ]

    def _adhoc(self, hours, user=None, project=None, **extra):
        vals = {
            "project_id": (project or self.project).id,
            "name": extra.get("name", "Informe pedido por el cliente"),
            "description": "<p>Pedido por mail</p>",
            "user_ids": [(6, 0, self.asistente.ids)],
            "planned_hours": hours,
            "execution_date": extra.get("execution_date", fields.Date.today()),
        }
        wizard = self.env["quoter.adhoc.task.wizard"].with_user(user or self.gerente).create(vals)
        action = wizard.action_confirm()
        return self.env["project.task"].browse(action["res_id"])

    def _timesheet(self, user, task, hours=1.0):
        employee = self.env["hr.employee"].sudo().search([("user_id", "=", user.id)])
        Line = self.env["account.analytic.line"].sudo()
        vals = {
            "name": "Trabajo",
            "project_id": task.project_id.id,
            "task_id": task.id,
            "employee_id": employee.id,
            "unit_amount": hours,
        }
        if "hour_type_id" in Line._fields:
            vals["hour_type_id"] = self.env["timesheet.hour.type"].search([], limit=1).id
        if "activity_date" in Line._fields:
            vals["activity_date"] = fields.Date.today()
        return Line.create(vals)

    def test_stock(self):
        stock = self.project._quoter_stock()
        self.assertEqual((stock["cap"], stock["planned"], stock["available"]), (100.0, 80.0, 20.0))
        self.assertEqual(self.project.quoter_stock_available, 20.0)

    def test_within_stock_created_approved(self):
        task = self._adhoc(15.0)
        self.assertTrue(task.quoter_is_adhoc)
        self.assertEqual(task.quoter_adhoc_state, "approved")
        self.assertFalse(task.parent_id)
        self.assertFalse(task.sale_line_id)
        self.assertEqual(task.quoter_adhoc_requested_by, self.gerente)
        self.assertEqual(task.quoter_adhoc_stock_at_request, 20.0)
        self.project.invalidate_cache()
        self.assertEqual(self.project.quoter_stock_available, 5.0)
        self.assertEqual(self.project.quoter_adhoc_hours, 15.0)
        # Admite carga de horas del asignado.
        self.assertTrue(self._timesheet(self.asistente, task))
        # El equipo ya no puede planificar sobre lo que tomó la Ad Hoc.
        with self.assertRaisesRegex(ValidationError, "stock"):
            self.task_c.write({"planned_hours": 16.0})
        self.task_c.write({"planned_hours": 15.0})
        # Ni subir la Ad Hoc por encima del stock.
        with self.assertRaisesRegex(ValidationError, "stock"):
            task.with_user(self.gerente).write({"planned_hours": 16.0})
        # Filtrable como Ad Hoc.
        found = self.env["project.task"].search(
            [("quoter_is_adhoc", "=", True), ("project_id", "=", self.project.id)]
        )
        self.assertEqual(found, task)

    def test_exceeding_stock_waits_for_socio(self):
        task = self._adhoc(25.0)
        self.assertEqual(task.quoter_adhoc_state, "pending")
        self.assertIn(self.socio.partner_id, task.message_partner_ids)
        self.assertTrue(task.activity_ids.filtered(lambda a: a.user_id == self.socio))
        # Pendiente no descuenta del stock ni admite carga de horas.
        self.project.invalidate_cache()
        self.assertEqual(self.project.quoter_stock_available, 20.0)
        with self.assertRaisesRegex(ValidationError, "pendiente de aprobación"):
            self._timesheet(self.asistente, task)
        # Ni el PM ni el equipo la aprueban; tampoco se cambian sus horas.
        self.assertFalse(task.with_user(self.gerente).quoter_adhoc_can_approve)
        with self.assertRaises(UserError):
            task.with_user(self.gerente).action_quoter_adhoc_approve()
        with self.assertRaises(UserError):
            task.with_user(self.gerente).write({"planned_hours": 5.0})
        # El Socio aprueba: se autorizan 5 h por encima del stock.
        self.assertTrue(task.with_user(self.socio).quoter_adhoc_can_approve)
        task.with_user(self.socio).action_quoter_adhoc_approve()
        self.assertEqual(task.quoter_adhoc_state, "approved")
        self.assertEqual(task.quoter_adhoc_approved_by, self.socio)
        self.assertTrue(task.quoter_adhoc_approval_date)
        self.assertEqual(task.quoter_adhoc_extra_hours, 5.0)
        self.assertFalse(task.activity_ids)
        self.project.invalidate_cache()
        self.assertEqual(self.project.quoter_stock_cap, 105.0)
        self.assertEqual(self.project.quoter_stock_available, 0.0)
        self.assertTrue(self._timesheet(self.asistente, task))

    def test_rejected(self):
        task = self._adhoc(25.0)
        task.with_user(self.socio).action_quoter_adhoc_reject()
        self.assertEqual(task.quoter_adhoc_state, "rejected")
        with self.assertRaisesRegex(ValidationError, "rechazada"):
            self._timesheet(self.asistente, task)
        self.project.invalidate_cache()
        self.assertEqual(self.project.quoter_stock_available, 20.0)

    def test_required_data_and_permissions(self):
        Wizard = self.env["quoter.adhoc.task.wizard"].with_user(self.gerente)
        # Sin proyecto no se crea.
        with self.assertRaises(Exception):
            with self.env.cr.savepoint():
                Wizard.create(
                    {
                        "name": "Sin proyecto",
                        "description": "<p>x</p>",
                        "planned_hours": 2.0,
                        "execution_date": fields.Date.today(),
                    }
                ).action_confirm()
        with self.assertRaisesRegex(UserError, "proyecto"):
            self.env["project.task"].with_user(self.gerente)._quoter_create_adhoc(
                self.env["project.project"],
                {"name": "x", "planned_hours": 1.0, "quoter_execution_date": fields.Date.today()},
            )
        with self.assertRaisesRegex(UserError, "estimación"):
            self._adhoc(0.0)
        with self.assertRaisesRegex(ValidationError, "fecha de ejecución"):
            self.env["project.task"].with_user(self.gerente)._quoter_create_adhoc(
                self.project,
                {"name": "Sin fecha", "description": "<p>x</p>", "planned_hours": 1.0},
            )
        # Solo el PM las crea.
        with self.assertRaisesRegex(UserError, "Solo el PM"):
            self._adhoc(1.0, user=self.analista)
        # No se marca una tarea como Ad Hoc por fuera del alta.
        with self.assertRaises(UserError):
            self.task_a.write({"quoter_is_adhoc": True})
        with self.assertRaises(UserError):
            self.env["project.task"].create(
                {
                    "name": "Marcada a mano",
                    "project_id": self.project.id,
                    "quoter_is_adhoc": True,
                    "quoter_adhoc_state": "approved",
                }
            )
        # Una Ad Hoc no cambia de proyecto.
        task = self._adhoc(1.0)
        other = self.env["project.project"].create({"name": "Otro"})
        with self.assertRaisesRegex(UserError, "proyecto"):
            task.write({"project_id": other.id})
