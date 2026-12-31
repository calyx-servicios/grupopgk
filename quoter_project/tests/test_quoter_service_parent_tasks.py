# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Stock de horas vendidas en Tareas Padre por servicio."""

import json

from lxml import etree

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import new_test_user

from .common import QuoterProjectCommon


@tagged("post_install", "-at_install")
class TestQuoterServiceParentTasks(QuoterProjectCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project_user = new_test_user(
            cls.env,
            login="quoter_prj_project_user",
            groups="base.group_user,project.group_project_user,"
            "hr_timesheet.group_hr_timesheet_user",
        )
        cls.project_admin = new_test_user(
            cls.env,
            login="quoter_prj_project_admin",
            groups="base.group_user,base.group_system,project.group_project_manager",
        )
        # Las horas vendidas de cada servicio salen de sus horas por rango.
        cls.hours_range = cls.env["quoter.area.complexity.range"].create(
            {"name": "Test rango tareas padre"}
        )
        cls.areas["Impuestos"].sudo().write(
            {"area_range_ids": [(4, cls.hours_range.id)]}
        )

    def _accepted_project(self, hours):
        """Acepta una cotización de Impuestos con las horas vendidas indicadas
        por servicio y devuelve su proyecto."""
        order = self._quotation({"Impuestos": self.products["Impuestos"]})
        lines = order.quoter_area_block_ids.order_line_ids.sorted("id")
        RangeHour = self.env["sale.order.line.range.hour"].sudo()
        for line, value in zip(lines, hours):
            row = line.quoter_range_hour_ids.filtered(
                lambda r: r.area_range_id == self.hours_range
            )
            if row:
                row.sudo().write({"hours": value})
            else:
                RangeHour.create(
                    {
                        "sale_line_id": line.id,
                        "area_range_id": self.hours_range.id,
                        "hours": value,
                    }
                )
            self.assertEqual(line.quoter_total_hours, value)
        order = self._accept(order)
        return self._projects(order)

    def _parent(self, project, product):
        return project.task_ids.filtered(
            lambda task: task.sale_line_id.product_id == product
        )

    def _child(self, parent, hours, user=None, name="Subtarea"):
        Task = self.env["project.task"].with_user(user or self.project_admin)
        return Task.create(
            {
                "name": name,
                "project_id": parent.project_id.id,
                "parent_id": parent.id,
                "planned_hours": hours,
                "description": "<p>Contexto y qué hay que desarrollar.</p>",
            }
        )

    def test_parent_task_per_service_with_sold_hours(self):
        project = self._accepted_project([10.0, 4.5])
        tasks = project.task_ids
        self.assertEqual(len(tasks), 2)
        for product, hours in zip(self.products["Impuestos"], (10.0, 4.5)):
            parent = self._parent(project, product)
            self.assertTrue(parent.quoter_is_service_parent)
            self.assertFalse(parent.parent_id)
            self.assertEqual(parent.quoter_sold_hours, hours)
            self.assertEqual(parent.planned_hours, hours)
            self.assertEqual(parent.sale_line_id.quoter_total_hours, hours)
            self.assertEqual(parent.quoter_available_hours, hours)
            # Nace con descripción: el formulario la exige para guardar.
            self.assertIn("Servicio vendido en la cotización", parent.description)

    def test_sold_hours_not_editable(self):
        project = self._accepted_project([10.0, 4.0])
        parent = self._parent(project, self.products["Impuestos"][0])
        pm = project.user_id
        for user in (pm, self.project_user, self.project_admin):
            for vals in (
                {"quoter_sold_hours": 20.0},
                {"planned_hours": 20.0},
                {"active": False},
                {"parent_id": self._parent(project, self.products["Impuestos"][1]).id},
            ):
                with self.assertRaises(UserError, msg="%s %s" % (user.login, vals)):
                    parent.with_user(user).sudo().write(vals)
        with self.assertRaises(UserError):
            parent.with_user(self.project_admin).sudo().unlink()
        # Tampoco se puede convertir otra tarea en Tarea Padre ni crear una a mano.
        child = self._child(parent, 1.0)
        with self.assertRaises(UserError):
            child.sudo().write({"quoter_is_service_parent": True})
        with self.assertRaises(UserError):
            self.env["project.task"].sudo().create(
                {
                    "name": "Tarea Padre manual",
                    "project_id": project.id,
                    "quoter_is_service_parent": True,
                    "quoter_sold_hours": 50.0,
                }
            )
        self.assertEqual(parent.quoter_sold_hours, 10.0)
        self.assertEqual(parent.planned_hours, 10.0)
        # El resto de la tarea se puede seguir editando.
        parent.with_user(self.project_admin).write({"description": "<p>Notas</p>"})

    def test_children_within_cap(self):
        project = self._accepted_project([10.0, 4.0])
        parent = self._parent(project, self.products["Impuestos"][0])
        first = self._child(parent, 6.0, name="Relevamiento")
        second = self._child(parent, 4.0, name="Liquidación")
        self.assertEqual(parent.subtask_planned_hours, 10.0)
        self.assertEqual(parent.quoter_available_hours, 0.0)
        with self.assertRaises(ValidationError):
            self._child(parent, 0.5)
        with self.assertRaises(ValidationError):
            first.write({"planned_hours": 7.0})
        # Las subtareas de las subtareas también cuentan.
        second.write({"planned_hours": 3.0})
        grandchild = self._child(second, 1.0)
        with self.assertRaises(ValidationError):
            grandchild.write({"planned_hours": 2.0})
        # Mover una subtarea a otra Tarea Padre controla el tope de destino.
        other = self._parent(project, self.products["Impuestos"][1])
        with self.assertRaises(ValidationError):
            first.write({"parent_id": other.id})
        # Archivar una subtarea libera sus horas.
        first.write({"active": False})
        self.assertEqual(parent.quoter_available_hours, 6.0)
        self._child(parent, 6.0)
        with self.assertRaises(ValidationError):
            first.write({"active": True})

    def test_error_message_shows_hours(self):
        project = self._accepted_project([5.0, 1.0])
        parent = self._parent(project, self.products["Impuestos"][0])
        with self.assertRaisesRegex(ValidationError, r"\(7:00 h\).*\(5:00 h\) en 2:00 h"):
            self._child(parent, 7.0)

    def test_planned_hours_readonly_in_form(self):
        arch = self.env["project.task"].fields_view_get(view_type="form")["arch"]
        doc = etree.fromstring(arch)
        nodes = doc.xpath("//field[@name='planned_hours'][not(ancestor::field)]")
        self.assertTrue(nodes)
        for node in nodes:
            readonly = json.loads(node.get("modifiers") or "{}").get("readonly")
            self.assertIn(["quoter_is_service_parent", "=", True], readonly)
            # Tareas fijas de Gerente y Socio: solo lectura para quien no es el PM.
            self.assertIn(["quoter_fixed_role", "!=", False], readonly)
            self.assertIn(["quoter_is_project_pm", "=", False], readonly)
