# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Cada colaborador consume solo las horas de sus tareas; el PM redistribuye."""

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import new_test_user

from .test_quoter_hours_move import TEAM_GROUPS, TestQuoterHoursMove


@tagged("post_install", "-at_install")
class TestQuoterForeignHours(TestQuoterHoursMove):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["hr.employee"].sudo().create(
            {"name": cls.gerente.name, "user_id": cls.gerente.id}
        )
        cls.otro = new_test_user(cls.env, login="quoter_fh_otro", groups=TEAM_GROUPS)

    # Evita correr de nuevo los tests heredados.
    test_availability = None
    test_move_keeps_total_and_logs = None
    test_only_own_tasks = None
    test_not_from_finished_task = None
    test_not_more_than_unconsumed = None
    test_single_task_requests_additional_hours = None
    test_calyx_requests_unchanged = None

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

    def test_timesheet_on_foreign_task_blocked(self):
        self._timesheet(self.analista, self.task_a)
        self._timesheet(self.asistente, self.task_c)
        with self.assertRaisesRegex(ValidationError, "está asignada a"):
            self._timesheet(self.analista, self.task_c)
        with self.assertRaisesRegex(ValidationError, "está asignada a"):
            self._timesheet(self.asistente, self.task_a)
        # El PM tampoco consume horas de las tareas del equipo.
        with self.assertRaises(ValidationError):
            self._timesheet(self.gerente, self.task_a)
        # En la Tarea Padre no se cargan horas: van en la tarea de cada uno.
        with self.assertRaisesRegex(ValidationError, "no tiene a nadie asignado"):
            self._timesheet(self.analista, self.parent)
        # Tampoco se puede pasar una línea propia a la tarea de un compañero.
        line = self._timesheet(self.analista, self.task_b)
        with self.assertRaises(ValidationError):
            line.write({"task_id": self.task_c.id})

    def test_timesheet_outside_quoter_unchanged(self):
        project = self.env["project.project"].create({"name": "Test proyecto común"})
        task = self.env["project.task"].create(
            {
                "name": "Tarea común",
                "project_id": project.id,
                "user_ids": [(6, 0, self.asistente.ids)],
                "description": "<p>Contexto</p>",
            }
        )
        self.assertTrue(self._timesheet(self.analista, task))

    def test_move_from_colleague_task_rejected(self):
        with self.assertRaisesRegex(UserError, "Solo puede mover horas"):
            self._move(self.analista, self.task_c, self.task_a, 5.0)
        with self.assertRaisesRegex(UserError, "Solo puede mover horas"):
            self._move(self.analista, self.task_a, self.task_c, 5.0)
        self.assertEqual((self.task_a.planned_hours, self.task_c.planned_hours), (40.0, 10.0))

    def test_direct_edit_of_colleague_hours_blocked(self):
        # En pantalla las horas de la tarea ajena quedan en solo lectura.
        self.assertTrue(self.task_c.with_user(self.analista).quoter_is_foreign_task)
        self.assertFalse(self.task_a.with_user(self.analista).quoter_is_foreign_task)
        self.assertFalse(self.task_c.with_user(self.gerente).quoter_is_foreign_task)
        self.assertFalse(self.parent.with_user(self.analista).quoter_is_foreign_task)
        with self.assertRaisesRegex(UserError, "Solo el PM redistribuye"):
            self.task_c.with_user(self.analista).write({"planned_hours": 1.0})
        with self.assertRaisesRegex(UserError, "solo el PM puede cambiar"):
            self.task_c.with_user(self.analista).write(
                {"user_ids": [(6, 0, self.analista.ids)]}
            )
        with self.assertRaisesRegex(UserError, "solo el PM puede cambiar"):
            self.task_c.with_user(self.asistente).write(
                {"user_ids": [(4, self.otro.id)]}
            )
        with self.assertRaisesRegex(UserError, "Solo el PM puede crear"):
            self.env["project.task"].with_user(self.analista).create(
                {
                    "name": "Para otro",
                    "project_id": self.project.id,
                    "parent_id": self.parent.id,
                    "planned_hours": 5.0,
                    "user_ids": [(6, 0, self.asistente.ids)],
                    "description": "<p>Contexto</p>",
                }
            )
        # Sobre sus propias tareas sigue pudiendo planificar.
        self.task_a.with_user(self.analista).write({"planned_hours": 45.0})
        self.assertEqual(self.task_a.planned_hours, 45.0)
        self.assertEqual(self.task_c.planned_hours, 10.0)
        self.assertEqual(self.task_c.user_ids, self.asistente)

    def test_pm_redistributes_between_collaborators(self):
        self.assertEqual(self.project.user_id, self.gerente)
        c = self.task_c.with_user(self.gerente)
        self.assertTrue(c.quoter_can_move_hours)
        wizard = self.env["quoter.task.hours.move.wizard"].with_user(self.gerente).new(
            {"source_task_id": self.task_a.id}
        )
        self.assertEqual(wizard.allowed_target_ids._origin, self.task_b | self.task_c)
        self._move(self.gerente, self.task_a, self.task_c, 8.0)
        self.assertEqual((self.task_a.planned_hours, self.task_c.planned_hours), (32.0, 18.0))
        move = self.env["quoter.task.hours.move"].search(
            [("parent_task_id", "=", self.parent.id)]
        )
        self.assertEqual(move.user_id, self.gerente)
        # El PM también ajusta y reasigna directamente.
        self.task_c.with_user(self.gerente).write(
            {"planned_hours": 12.0, "user_ids": [(6, 0, self.otro.ids)]}
        )
        self.assertEqual(self.task_c.user_ids, self.otro)
        # Las reglas de consumo siguen valiendo para el PM.
        self._timesheet(self.analista, self.task_a, 30.0)
        with self.assertRaisesRegex(UserError, "sin consumir"):
            self._move(self.gerente, self.task_a, self.task_b, 3.0)
