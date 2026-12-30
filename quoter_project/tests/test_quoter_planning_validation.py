# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""El equipo valida la planificación inicial del servicio antes de cargar horas."""

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, tagged
from odoo.tests.common import new_test_user

from .test_quoter_hours_move import TEAM_GROUPS, TestQuoterHoursMove


@tagged("post_install", "-at_install")
class TestQuoterPlanningValidation(TestQuoterHoursMove):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.otro = new_test_user(cls.env, login="quoter_pv_otro", groups=TEAM_GROUPS)

    # Evita correr de nuevo los tests heredados.
    test_availability = None
    test_move_keeps_total_and_logs = None
    test_only_own_tasks = None
    test_not_from_finished_task = None
    test_not_more_than_unconsumed = None
    test_single_task_requests_additional_hours = None
    test_calyx_requests_unchanged = None

    def setUp(self):
        # El setUp heredado valida la planificación; acá se parte de un servicio nuevo.
        super().setUp()
        order = self._quotation({"Impuestos": self.products["Impuestos"][:1]})
        line = order.quoter_area_block_ids.order_line_ids
        self.env["sale.order.line.range.hour"].sudo().create(
            {"sale_line_id": line.id, "area_range_id": self.hours_range.id, "hours": 100.0}
        )
        order = self._accept(order)
        self.project = self._projects(order)
        self.parent = self.project.task_ids.filtered("quoter_is_service_parent")
        self.task_a = self._task("Relevamiento", 40.0, self.analista)
        self.task_c = self._task("Carga de datos", 10.0, self.asistente)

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

    def _reject(self, user, comment):
        action = self.parent.with_user(user).action_quoter_planning_open_reject()
        wizard = Form(
            self.env[action["res_model"]].with_user(user).with_context(**action["context"])
        )
        wizard.comment = comment
        return wizard.save().action_confirm()

    def _pm_activities(self):
        return self.parent.sudo().activity_ids.filtered(
            lambda a: a.summary == "Ajustar planificación"
        )

    def test_new_service_starts_pending_and_blocks_hours(self):
        self.assertEqual(self.parent.quoter_planning_state, "pending")
        self.assertEqual(self.task_a.quoter_service_planning_state, "pending")
        with self.assertRaisesRegex(ValidationError, "todavía no fue validada"):
            self._timesheet(self.analista, self.task_a)
        with self.assertRaisesRegex(ValidationError, "todavía no fue validada"):
            self._timesheet(self.asistente, self.task_c)
        # Las tareas fuera de un servicio no cambian.
        other = self.env["project.task"].create(
            {
                "name": "Tarea suelta",
                "project_id": self.project.id,
                "user_ids": [(6, 0, self.analista.ids)],
                "description": "<p>Contexto</p>",
            }
        )
        self._timesheet(self.analista, other)

    def test_validate_records_user_and_date(self):
        parent = self.parent.with_user(self.analista)
        self.assertTrue(parent.quoter_planning_can_validate)
        self.assertTrue(self.parent.with_user(self.asistente).quoter_planning_can_validate)
        before = fields.Datetime.now()
        parent.action_quoter_planning_validate()
        self.assertEqual(self.parent.quoter_planning_state, "validated")
        self.assertEqual(self.parent.quoter_planning_validated_by, self.analista)
        self.assertGreaterEqual(self.parent.quoter_planning_validated_date, before)
        self.assertIn("Planificación validada por", self.parent.message_ids[0].body)
        # Ya se cargan horas, cada uno en sus tareas.
        self._timesheet(self.analista, self.task_a)
        self._timesheet(self.asistente, self.task_c)
        # No se valida dos veces.
        self.assertFalse(parent.quoter_planning_can_validate)
        with self.assertRaisesRegex(UserError, "no está pendiente"):
            parent.action_quoter_planning_validate()

    def test_only_team_validates(self):
        for user in (self.otro, self.gerente):
            self.assertFalse(self.parent.with_user(user).quoter_planning_can_validate)
            with self.assertRaises(AccessError):
                self.parent.with_user(user).action_quoter_planning_validate()
        # Nadie la valida escribiendo el campo.
        with self.assertRaisesRegex(UserError, "se registra con sus botones"):
            self.parent.with_user(self.gerente).write({"quoter_planning_state": "validated"})
        # Las tareas fijas de Gerente y Socio no son el equipo que valida.
        self.parent.with_user(self.gerente).action_quoter_create_fixed_tasks()
        self.assertNotIn(self.gerente, self.parent._quoter_planning_team())

    def test_without_team_cannot_validate(self):
        (self.task_a | self.task_c).sudo().write({"user_ids": [(5, 0, 0)]})
        with self.assertRaisesRegex(UserError, "no tiene colaboradores asignados"):
            self.parent.sudo().action_quoter_planning_validate()

    def test_reject_requires_comment_and_notifies_pm(self):
        with self.assertRaisesRegex(UserError, "no alcanzan"):
            self._reject(self.analista, "")
        with self.assertRaisesRegex(UserError, "no alcanzan"):
            self.parent.with_user(self.analista)._quoter_planning_reject("   ")
        self._reject(self.analista, "La carga de datos lleva 30 h más.")
        parent = self.parent
        self.assertEqual(parent.quoter_planning_state, "rejected")
        self.assertEqual(parent.quoter_planning_rejected_by, self.analista)
        self.assertEqual(parent.quoter_planning_reject_comment, "La carga de datos lleva 30 h más.")
        activity = self._pm_activities()
        self.assertEqual(len(activity), 1)
        self.assertEqual(activity.user_id, self.project.user_id)
        self.assertIn("30 h más", activity.note)
        with self.assertRaisesRegex(ValidationError, "rechazada"):
            self._timesheet(self.analista, self.task_a)
        # Rechazada no se valida: primero el PM la reenvía.
        with self.assertRaises(UserError):
            self.parent.with_user(self.analista).action_quoter_planning_validate()

    def test_pm_resubmits_and_team_validates(self):
        self._reject(self.asistente, "Faltan horas de carga.")
        with self.assertRaises(AccessError):
            self.parent.with_user(self.analista).action_quoter_planning_resubmit()
        # El PM ajusta y reenvía: la actividad queda hecha.
        self.task_c.with_user(self.gerente).write({"planned_hours": 30.0})
        self.parent.with_user(self.gerente).action_quoter_planning_resubmit()
        self.assertEqual(self.parent.quoter_planning_state, "pending")
        self.assertFalse(self._pm_activities())
        self.parent.with_user(self.asistente).action_quoter_planning_validate()
        self.assertEqual(self.parent.quoter_planning_validated_by, self.asistente)
        # El último rechazo queda a la vista.
        self.assertEqual(self.parent.quoter_planning_reject_comment, "Faltan horas de carga.")
        self._timesheet(self.asistente, self.task_c)

    def test_validation_survives_later_changes(self):
        self.parent.with_user(self.analista).action_quoter_planning_validate()
        self.task_a.with_user(self.gerente).write({"planned_hours": 45.0})
        self.assertEqual(self.parent.quoter_planning_state, "validated")
        self._timesheet(self.analista, self.task_a)

    def test_pm_adds_subtask_from_parent_form(self):
        # Desde la pestaña Sub-tareas de la Tarea Padre: el formulario recalcula el
        # equipo sobre el registro en edición, con la subtarea nueva todavía sin guardar.
        with Form(self.parent.with_user(self.gerente)) as form:
            with form.child_ids.new() as sub:
                sub.name = "Revisión final"
                sub.planned_hours = 5.0
                sub.user_ids.add(self.otro)
                if "description" in sub._view["fields"]:
                    sub.description = "<p>Contexto</p>"
        new = self.parent.child_ids.filtered(lambda t: t.name == "Revisión final")
        self.assertEqual(len(new), 1)
        self.assertIn(self.otro, self.parent._quoter_planning_team())
        self.assertTrue(self.parent.with_user(self.otro).quoter_planning_can_validate)
