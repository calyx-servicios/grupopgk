# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Reasignación de horas entre tareas propias y solicitud con una sola tarea."""

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import new_test_user

from .common import QuoterProjectCommon

TEAM_GROUPS = (
    "base.group_user,project.group_project_manager,"
    "hr_timesheet.group_hr_timesheet_user,hr.group_hr_user"
)


@tagged("post_install", "-at_install")
class TestQuoterHoursMove(QuoterProjectCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.analista = new_test_user(cls.env, login="quoter_mv_analista", groups=TEAM_GROUPS)
        cls.asistente = new_test_user(cls.env, login="quoter_mv_asistente", groups=TEAM_GROUPS)
        cls.contratos.groups_id = [
            (4, cls.env.ref("project_hours_request.group_project_hours_request_contratos").id)
        ]
        # El gerente del área es el PM del proyecto: resuelve las solicitudes.
        cls.gerente.groups_id = [
            (4, cls.env.ref(xmlid).id) for xmlid in TEAM_GROUPS.split(",")
        ]
        Employee = cls.env["hr.employee"].sudo()
        for user in (cls.analista, cls.asistente):
            Employee.create({"name": user.name, "user_id": user.id})
        cls.hours_range = cls.env["quoter.area.complexity.range"].create(
            {"name": "Test rango mover horas"}
        )
        cls.areas["Impuestos"].sudo().write({"area_range_ids": [(4, cls.hours_range.id)]})

    def setUp(self):
        super().setUp()
        order = self._quotation({"Impuestos": self.products["Impuestos"][:1]})
        line = order.quoter_area_block_ids.order_line_ids
        self.env["sale.order.line.range.hour"].sudo().create(
            {"sale_line_id": line.id, "area_range_id": self.hours_range.id, "hours": 100.0}
        )
        order = self._accept(order)
        self.project = self._projects(order)
        self.parent = self.project.task_ids.filtered("quoter_is_service_parent")
        # Analista con dos tareas (40 + 30), asistente con una (10): 20 h sin planificar.
        self.task_a = self._task("Relevamiento", 40.0, self.analista)
        self.task_b = self._task("Papeles de trabajo", 30.0, self.analista)
        self.task_c = self._task("Carga de datos", 10.0, self.asistente)
        # El equipo valida la planificación: recién entonces se cargan horas.
        self.parent.with_user(self.analista).action_quoter_planning_validate()

    def _task(self, name, hours, user):
        return self.env["project.task"].create(
            {
                "name": name,
                "project_id": self.project.id,
                "parent_id": self.parent.id,
                "planned_hours": hours,
                "user_ids": [(6, 0, user.ids)],
                "description": "<p>Contexto</p>",
            }
        )

    def _move(self, user, source, target, hours):
        wizard = (
            self.env["quoter.task.hours.move.wizard"]
            .with_user(user)
            .create(
                {"source_task_id": source.id, "target_task_id": target.id, "hours": hours}
            )
        )
        return wizard.action_confirm()

    def test_availability(self):
        a = self.task_a.with_user(self.analista)
        self.assertTrue(a.quoter_can_move_hours)
        self.assertFalse(a.quoter_is_single_own_task)
        self.assertFalse(a.can_request_additional_hours)
        c = self.task_c.with_user(self.asistente)
        self.assertFalse(c.quoter_can_move_hours)
        self.assertTrue(c.quoter_is_single_own_task)
        self.assertTrue(c.can_request_additional_hours)
        with self.assertRaises(UserError):
            c.action_quoter_open_move_hours()
        # Las opciones de destino son solo las otras tareas propias.
        wizard = self.env["quoter.task.hours.move.wizard"].with_user(self.analista).new(
            {"source_task_id": self.task_a.id}
        )
        self.assertEqual(wizard.allowed_target_ids._origin, self.task_b)
        # La Tarea Padre no se reasigna.
        self.assertFalse(self.parent.with_user(self.analista).quoter_can_move_hours)

    def test_move_keeps_total_and_logs(self):
        total = self.parent.subtask_planned_hours
        self._move(self.analista, self.task_a, self.task_b, 10.0)
        self.assertEqual(self.task_a.planned_hours, 30.0)
        self.assertEqual(self.task_b.planned_hours, 40.0)
        self.assertEqual(self.parent.subtask_planned_hours, total)
        move = self.env["quoter.task.hours.move"].search(
            [("parent_task_id", "=", self.parent.id)]
        )
        self.assertEqual(len(move), 1)
        self.assertEqual(move.user_id, self.analista)
        self.assertEqual(move.source_task_id, self.task_a)
        self.assertEqual(move.target_task_id, self.task_b)
        self.assertEqual(move.hours, 10.0)
        self.assertEqual((move.source_hours_before, move.target_hours_before), (40.0, 30.0))
        self.assertIn("movió 10:00 h", self.task_b.message_ids[0].body)
        self.assertEqual(self.task_a.quoter_hours_move_count, 1)
        self.assertEqual(self.parent.quoter_hours_move_count, 1)

    def test_only_own_tasks(self):
        with self.assertRaises(UserError):
            self._move(self.analista, self.task_a, self.task_c, 5.0)
        with self.assertRaises(UserError):
            self._move(self.asistente, self.task_a, self.task_c, 5.0)
        self.assertEqual(self.task_a.planned_hours, 40.0)

    def test_not_from_finished_task(self):
        closed = self.env["project.task.type"].create(
            {"name": "Test cerrada", "is_closed": True, "project_ids": [(4, self.project.id)]}
        )
        self.task_a.sudo().with_context(skip_estimated_hours_editor_check=True).write(
            {"stage_id": closed.id}
        )
        with self.assertRaisesRegex(UserError, "Finalizada"):
            self._move(self.analista, self.task_a, self.task_b, 5.0)
        # Hacia una tarea finalizada no está pedido como restricción.
        self._move(self.analista, self.task_b, self.task_a, 5.0)

    def test_not_more_than_unconsumed(self):
        employee = self.env["hr.employee"].sudo().search([("user_id", "=", self.analista.id)])
        Line = self.env["account.analytic.line"].sudo()
        vals = {
            "name": "Trabajo",
            "project_id": self.project.id,
            "task_id": self.task_a.id,
            "employee_id": employee.id,
            "unit_amount": 35.0,
        }
        if "hour_type_id" in Line._fields:
            vals["hour_type_id"] = self.env["timesheet.hour.type"].search([], limit=1).id
        if "activity_date" in Line._fields:
            vals["activity_date"] = fields.Date.today()
        Line.create(vals)
        with self.assertRaisesRegex(UserError, "5:00 h planificadas sin consumir"):
            self._move(self.analista, self.task_a, self.task_b, 6.0)
        self._move(self.analista, self.task_a, self.task_b, 5.0)
        self.assertEqual(self.task_a.planned_hours, 35.0)

    def test_single_task_requests_additional_hours(self):
        action = self.task_c.with_user(self.asistente).action_open_hours_request_wizard()
        wizard = (
            self.env[action["res_model"]]
            .with_user(self.asistente)
            .with_context(action["context"])
            .create({"requested_hours": 5.0, "reason": "Más volumen de facturas"})
        )
        self.assertTrue(wizard.quoter_service_task)
        request = self.env["project.task.hours.request"].browse(
            wizard.action_confirm()["res_id"]
        )
        self.assertTrue(request.quoter_task_request)
        self.assertEqual(request.previous_hours_cap, 10.0)
        self.assertEqual(request.new_hours_cap, 15.0)
        request.with_user(self.gerente).write({"quoter_adjustment_reason": "pgk"})
        request.with_user(self.gerente).action_approve()
        self.assertEqual(request.state, "approved")
        self.assertEqual(self.task_c.planned_hours, 15.0)
        self.assertEqual(self.task_c.hours_cap, 0.0)
        # Más de lo que queda sin planificar en la Tarea Padre (15 h): no se aprueba.
        big = self.env["project.task.hours.request"].with_user(self.asistente).create(
            {"task_id": self.task_c.id, "requested_hours": 16.0, "reason": "Mucho más"}
        )
        big.with_user(self.gerente).write({"quoter_adjustment_reason": "pgk"})
        with self.assertRaisesRegex(UserError, "sin planificar"):
            big.with_user(self.gerente).action_approve()
        self.assertEqual(big.state, "pending")

    def test_calyx_requests_unchanged(self):
        """Fuera de un servicio PGK la solicitud sigue con las reglas de Calyx."""
        loose = self.env["project.task"].create(
            {"name": "Suelta", "project_id": self.project.id, "description": "<p>x</p>"}
        )
        with self.assertRaisesRegex(UserError, "Desarrollo"):
            self.env["project.task.hours.request"].create(
                {"task_id": loose.id, "requested_hours": 5.0, "reason": "x"}
            )
