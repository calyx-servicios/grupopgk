# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Tareas hijas fijas de Gerente y Socio dentro de la Tarea Padre."""

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import new_test_user

from .common import QuoterProjectCommon

# hr.group_hr_user: sin él, otro módulo de la base falla al cargar horas (lee el
# empleado con el modelo público).
PROJECT_GROUPS = (
    "project.group_project_manager,hr_timesheet.group_hr_timesheet_user,"
    "hr.group_hr_user"
)


@tagged("post_install", "-at_install")
class TestQuoterFixedTasks(QuoterProjectCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # El gerente del área es el PM del proyecto; el socio es el de la propuesta.
        for user in (cls.gerente, cls.socio):
            user.groups_id = [
                (4, cls.env.ref(xmlid).id) for xmlid in PROJECT_GROUPS.split(",")
            ]
        cls.analista = new_test_user(
            cls.env,
            login="quoter_prj_analista",
            groups="base.group_user," + PROJECT_GROUPS,
        )
        Employee = cls.env["hr.employee"].sudo()
        for user in (cls.gerente, cls.socio, cls.analista):
            Employee.create({"name": user.name, "user_id": user.id})
        cls.hours_range = cls.env["quoter.area.complexity.range"].create(
            {"name": "Test rango tareas fijas"}
        )
        Range = cls.env["quoter.area.complexity.range"]
        cls.role_ranges = {}
        for label in ("Gerente", "Socio"):
            cls.role_ranges[label] = Range.search([("name", "=", label)], limit=1) or (
                Range.create({"name": label})
            )
        cls.areas["Impuestos"].sudo().write(
            {
                "area_range_ids": [
                    (4, r.id)
                    for r in cls.hours_range | cls.role_ranges["Gerente"] | cls.role_ranges["Socio"]
                ]
            }
        )

    def setUp(self):
        super().setUp()
        order = self._quotation({"Impuestos": self.products["Impuestos"][:1]})
        line = order.quoter_area_block_ids.order_line_ids
        # 100 h vendidas: 80 del equipo, 12 cotizadas de Gerente y 8 de Socio.
        RangeHour = self.env["sale.order.line.range.hour"].sudo()
        for area_range, hours in (
            (self.hours_range, 80.0),
            (self.role_ranges["Gerente"], 12.0),
            (self.role_ranges["Socio"], 8.0),
        ):
            row = line.quoter_range_hour_ids.filtered(
                lambda r, a=area_range: r.area_range_id == a
            )
            if row:
                row.write({"hours": hours})
            else:
                RangeHour.create(
                    {"sale_line_id": line.id, "area_range_id": area_range.id, "hours": hours}
                )
        self.assertEqual(line.quoter_total_hours, 100.0)
        order = self._accept(order)
        self.project = self._projects(order)
        self.parent = self.project.task_ids.filtered("quoter_is_service_parent")
        # Planificación ya validada por el equipo: acá se prueba quién carga horas.
        self.parent.with_context(quoter_planning_workflow=True).write(
            {"quoter_planning_state": "validated"}
        )

    def _fixed(self, role):
        return self.parent.child_ids.filtered(lambda t: t.quoter_fixed_role == role)

    def _create_fixed(self, gerente_hours=10.0, socio_hours=5.0):
        self.parent.with_user(self.gerente).action_quoter_create_fixed_tasks()
        self._fixed("gerente").with_user(self.gerente).write({"planned_hours": gerente_hours})
        self._fixed("socio").with_user(self.gerente).write({"planned_hours": socio_hours})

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
        # Datos que exigen otros módulos de la base para cada carga de horas.
        if "hour_type_id" in Line._fields:
            vals["hour_type_id"] = self.env["timesheet.hour.type"].search([], limit=1).id
        if "activity_date" in Line._fields:
            vals["activity_date"] = fields.Date.today()
        # El control mira el empleado de la línea, no quién la crea.
        return Line.create(vals)

    def test_pm_creates_fixed_tasks(self):
        self.assertEqual(self.project.user_id, self.gerente)
        self.assertTrue(self.parent.with_user(self.gerente).quoter_is_project_pm)
        self.assertFalse(self.parent.with_user(self.analista).quoter_is_project_pm)
        self.parent.with_user(self.gerente).action_quoter_create_fixed_tasks()
        gerente_task, socio_task = self._fixed("gerente"), self._fixed("socio")
        self.assertEqual(gerente_task.user_ids, self.gerente)
        self.assertEqual(socio_task.user_ids, self.socio)
        # Parten de las horas cotizadas para cada rol.
        self.assertEqual(gerente_task.planned_hours, 12.0)
        self.assertEqual(socio_task.planned_hours, 8.0)
        self.assertTrue(self.parent.quoter_has_fixed_tasks)
        # No duplica.
        self.parent.with_user(self.gerente).action_quoter_create_fixed_tasks()
        self.assertEqual(len(self.parent.child_ids), 2)

    def test_team_remainder(self):
        self._create_fixed(10.0, 5.0)
        self.assertEqual(self.parent.quoter_fixed_hours, 15.0)
        self.assertEqual(self.parent.quoter_team_hours, 85.0)
        Task = self.env["project.task"].with_user(self.analista)
        vals = {
            "name": "Papeles de trabajo",
            "project_id": self.project.id,
            "parent_id": self.parent.id,
            "description": "<p>Contexto</p>",
        }
        with self.assertRaises(ValidationError):
            Task.create(dict(vals, planned_hours=86.0))
        Task.create(dict(vals, planned_hours=85.0))
        self.assertEqual(self.parent.quoter_available_hours, 0.0)
        # Las horas de analistas no cambian el remanente: solo lo reducen las fijas.
        self.assertEqual(self.parent.quoter_team_hours, 85.0)

    def test_analyst_cannot_edit_or_delete(self):
        self._create_fixed()
        for task in (self._fixed("gerente"), self._fixed("socio")):
            as_analyst = task.with_user(self.analista)
            for vals in (
                {"planned_hours": 1.0},
                {"name": "Otra"},
                {"user_ids": [(6, 0, self.analista.ids)]},
                {"description": "<p>Cambio</p>"},
                {"active": False},
            ):
                with self.assertRaises(AccessError, msg=str(vals)):
                    as_analyst.write(vals)
            with self.assertRaises(AccessError):
                as_analyst.unlink()
        with self.assertRaises(AccessError):
            self.parent.with_user(self.analista).action_quoter_create_fixed_tasks()
        with self.assertRaises(UserError):
            self.env["project.task"].with_user(self.analista).create(
                {
                    "name": "Socio bis",
                    "project_id": self.project.id,
                    "parent_id": self.parent.id,
                    "quoter_fixed_role": "socio",
                    "user_ids": [(6, 0, self.analista.ids)],
                    "description": "<p>x</p>",
                }
            )

    def test_assigned_user_works_but_does_not_replan(self):
        self._create_fixed()
        socio_task = self._fixed("socio").with_user(self.socio)
        socio_task.write({"description": "<p>Avance del socio</p>"})
        for vals in ({"planned_hours": 50.0}, {"user_ids": [(6, 0, self.gerente.ids)]}):
            with self.assertRaises(AccessError):
                socio_task.write(vals)
        # El PM sí replanifica y reasigna.
        pm_task = self._fixed("socio").with_user(self.gerente)
        pm_task.write({"planned_hours": 8.0})
        with self.assertRaises(ValidationError):
            pm_task.write({"user_ids": [(5, 0, 0)]})

    def test_only_assigned_user_logs_hours(self):
        self._create_fixed()
        socio_task, gerente_task = self._fixed("socio"), self._fixed("gerente")
        self._timesheet(self.socio, socio_task)
        self._timesheet(self.gerente, gerente_task)
        for user, task in (
            (self.analista, socio_task),
            (self.gerente, socio_task),
            (self.analista, gerente_task),
            (self.socio, gerente_task),
        ):
            with self.assertRaises(ValidationError, msg="%s %s" % (user.login, task.name)):
                self._timesheet(user, task)
        # Desde el formulario de la tarea, el control es el de la línea de horas.
        employee = self.env["hr.employee"].sudo().search([("user_id", "=", self.analista.id)])
        line_vals = {
            "name": "Desde la tarea",
            "project_id": self.project.id,
            "employee_id": employee.id,
            "unit_amount": 1.0,
        }
        Line = self.env["account.analytic.line"]
        if "hour_type_id" in Line._fields:
            line_vals["hour_type_id"] = self.env["timesheet.hour.type"].search([], limit=1).id
        if "activity_date" in Line._fields:
            line_vals["activity_date"] = fields.Date.today()
        with self.assertRaisesRegex(ValidationError, "Solo .* puede cargar horas"):
            # El formulario reenvía la descripción con marcas del editor: no es
            # una edición si el texto no cambió.
            socio_task.with_user(self.analista).write(
                {
                    "description": (socio_task.description or "").replace(
                        "<p>", '<p data-last-history-steps="1">', 1
                    ),
                    "timesheet_ids": [(0, 0, line_vals)],
                }
            )
        # Tampoco se puede mover una línea propia a la tarea fija de otro.
        own_task = (
            self.env["project.task"]
            .sudo()
            .create(
                {
                    "name": "Tarea del analista",
                    "project_id": self.project.id,
                    "parent_id": self.parent.id,
                    "user_ids": [(6, 0, self.analista.ids)],
                    "description": "<p>Contexto</p>",
                }
            )
        )
        line = self._timesheet(self.analista, own_task)
        with self.assertRaises(ValidationError):
            line.write({"task_id": socio_task.id})

    def test_timesheet_over_sold_quantity_on_accepted_proposal(self):
        """Cargar más horas que la cantidad de la línea (1 en el cotizador) dispara
        el aviso de venta adicional de Odoo, que escribe en la línea de una propuesta
        Aceptada: no debe bloquearse."""
        self._create_fixed()
        self._timesheet(self.socio, self._fixed("socio"), hours=3.0)
        self.env["base"].flush()
        self.assertEqual(sum(self._fixed("socio").timesheet_ids.mapped("unit_amount")), 3.0)

    def test_fixed_task_must_hang_from_service_parent(self):
        self._create_fixed()
        other = self.env["project.task"].sudo().create(
            {"name": "Suelta", "project_id": self.project.id, "description": "<p>x</p>"}
        )
        with self.assertRaises(ValidationError):
            self._fixed("socio").with_user(self.gerente).write({"parent_id": other.id})
