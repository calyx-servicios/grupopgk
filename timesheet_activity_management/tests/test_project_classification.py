from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged
from odoo.tools.safe_eval import safe_eval

from .common import ClassificationCommon


@tagged("post_install", "-at_install")
class TestProjectClassification(ClassificationCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.odoo_project = cls._create_project("Odoo", is_odoo_project=True)
        cls.rpa_project = cls._create_project("RPA", is_rpa_project=True)

    @classmethod
    def _create_project(cls, name, **values):
        return cls.env["project.project"].create(dict({
            "name": "Classification %s project" % name,
            "allow_timesheets": True,
            "privacy_visibility": "employees",
            "company_id": cls.strict.id,
        }, **values))

    def test_required_by_company_and_project(self):
        for employee, project, expected in (
            (self.strict_employee, self.odoo_project, True),
            (self.strict_employee, self.project, True),
            (self.strict_employee, self.rpa_project, False),
            (self.free_employee, self.odoo_project, False),
            (self.free_employee, self.rpa_project, False),
        ):
            with self.subTest(employee=employee.name, project=project.name):
                if expected:
                    with self.assertRaises(ValidationError), \
                            self.env.cr.savepoint():
                        self._create_line(employee, project_id=project.id)
                else:
                    line = self._create_line(employee, project_id=project.id)
                    self.assertFalse(line.hour_classification_required)

    def test_projects_start_unmarked(self):
        self.assertFalse(self.project.is_odoo_project)
        self.assertFalse(self.project.is_rpa_project)

    def test_project_cannot_be_both(self):
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.odoo_project.is_rpa_project = True

    def test_form_keeps_a_single_check(self):
        form = Form(self.odoo_project)
        form.is_rpa_project = True
        self.assertFalse(form.is_odoo_project)
        form.is_odoo_project = True
        self.assertFalse(form.is_rpa_project)

    def test_moving_hours_between_projects(self):
        line = self._create_line(
            self.strict_employee, project_id=self.rpa_project.id)
        line.write({"project_id": self.odoo_project.id})
        self.assertEqual(line.project_id, self.odoo_project)
        self.assertFalse(line.hour_type_id)
        line.write(self._classification())
        line.write({"project_id": self.rpa_project.id})
        self.assertEqual(line.hour_type_id, self.hour_type)
        self.assertEqual(line.activity_date, fields.Date.today())

    def test_data_is_kept_when_project_becomes_rpa(self):
        line = self._create_line(
            self.strict_employee, project_id=self.odoo_project.id,
            **self._classification())
        self.odoo_project.write({
            "is_odoo_project": False, "is_rpa_project": True})
        line.invalidate_cache()
        line.write({"unit_amount": 2.0, "name": "/"})
        self.assertFalse(line.hour_classification_required)
        self.assertEqual(line.hour_type_id, self.hour_type)
        self.assertEqual(line.activity_date, fields.Date.today())

    def test_pending_report_excludes_rpa_projects(self):
        self.strict.require_hour_classification = False
        lines = self._create_line(
            self.strict_employee, project_id=self.odoo_project.id)
        lines |= self._create_line(
            self.strict_employee, project_id=self.rpa_project.id)
        self.strict.require_hour_classification = True
        lines.flush()
        self.strict.flush()
        action = self.env.ref(
            "timesheet_activity_management.action_management_hours_pending")
        pending = self.env["timesheet.management.report"].search(
            safe_eval(action.domain) + [("id", "in", lines.ids)])
        self.assertEqual(pending.project_id, self.odoo_project)

    def test_rpa_task(self):
        task = self.env["project.task"].create({
            "name": "RPA task",
            "description": "<p>Context and scope</p>",
            "project_id": self.rpa_project.id,
        })
        form = Form(task.with_user(self.strict_user))
        self.assertFalse(form.show_hour_classification)
        with form.timesheet_ids.new() as line:
            line.employee_id = self.strict_employee
            line.name = "RPA work"
            line.unit_amount = 1.0
        self.assertFalse(form.show_hour_classification)
        form.save()
        self.assertFalse(task.timesheet_ids.hour_type_id)

    def test_sheet_with_both_kinds_of_project(self):
        sheet = self.env["timesheet.sige"].create({
            "employee_id": self.strict_employee.id,
        })
        form = Form(sheet)
        with form.timesheet_ids.new() as line:
            line.project_id = self.rpa_project
            line.name = "RPA work"
            line.unit_amount = 1.0
        self.assertFalse(form.show_hour_classification)
        with form.timesheet_ids.new() as line:
            line.project_id = self.odoo_project
            line.name = "Odoo work"
            line.unit_amount = 1.0
        self.assertTrue(form.show_hour_classification)
        with self.assertRaisesRegex(AssertionError, "is a required field"):
            form.save()
        with form.timesheet_ids.edit(1) as line:
            line.activity_date = sheet.start_of_period
            line.hour_type_id = self.hour_type
        form.save()
        by_project = {
            line.project_id: line.hour_type_id for line in sheet.timesheet_ids}
        self.assertFalse(by_project[self.rpa_project])
        self.assertEqual(by_project[self.odoo_project], self.hour_type)

    def _create_old_task(self, project, employee=None):
        """Tarea con una hora cargada antes de que se exigiera clasificar."""
        task = self.env["project.task"].create({
            "name": "Task in the wrong project",
            "description": "<p>Context and scope</p>",
            "project_id": project.id,
        })
        self.strict.require_hour_classification = False
        line = self._create_line(
            employee or self.strict_employee, project_id=project.id,
            task_id=task.id)
        self.strict.require_hour_classification = True
        line.invalidate_cache()
        return task, line

    def test_task_project_change_accepts_old_hours(self):
        for origin, target in (
            (self.project, self.odoo_project),
            (self.rpa_project, self.odoo_project),
            (self.odoo_project, self.rpa_project),
        ):
            with self.subTest(origin=origin.name, target=target.name):
                task, line = self._create_old_task(origin)
                task.write({"project_id": target.id})
                self.assertEqual(line.project_id, target)
                self.assertFalse(line.hour_type_id)
                self.assertFalse(line.activity_date)

    def test_task_project_change_keeps_classification(self):
        task, line = self._create_old_task(self.project)
        line.write(self._classification())
        task.write({"project_id": self.odoo_project.id})
        self.assertEqual(line.project_id, self.odoo_project)
        self.assertEqual(line.hour_type_id, self.hour_type)

    def test_task_project_change_by_its_user(self):
        task, line = self._create_old_task(self.project)
        task.with_user(self.strict_user).write({
            "project_id": self.odoo_project.id})
        self.assertEqual(line.project_id, self.odoo_project)

    def test_task_project_change_by_approver(self):
        task, line = self._create_old_task(self.project)
        task.with_user(self.approver).write({
            "project_id": self.odoo_project.id})
        self.assertEqual(line.project_id, self.odoo_project)

    def test_old_hours_can_be_edited(self):
        task, line = self._create_old_task(self.project)
        task.write({
            "project_id": self.odoo_project.id,
            "timesheet_ids": [(1, line.id, {"unit_amount": 2.0})],
        })
        line.write({"name": "Corrected", "unit_amount": 3.0})
        self.assertEqual(line.project_id, self.odoo_project)
        self.assertEqual(line.unit_amount, 3.0)
        self.assertFalse(line.hour_type_id)

    def test_old_hours_can_be_edited_in_the_form(self):
        task, line = self._create_old_task(self.project)
        form = Form(task.with_user(self.strict_user))
        self.assertTrue(form.show_hour_classification)
        form.project_id = self.odoo_project
        with form.timesheet_ids.edit(0) as line_form:
            line_form.unit_amount = 2.0
        form.save()
        self.assertEqual(line.unit_amount, 2.0)
        self.assertEqual(line.project_id, self.odoo_project)

    def test_new_hours_are_checked_when_the_project_changes(self):
        task, line = self._create_old_task(self.project)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            task.write({
                "project_id": self.odoo_project.id,
                "timesheet_ids": [(0, 0, {
                    "name": "New work", "unit_amount": 1.0,
                    "project_id": self.odoo_project.id,
                    "employee_id": self.strict_employee.id,
                })],
            })

    def test_new_hours_with_only_a_task_are_checked(self):
        """El proyecto se calcula desde la tarea."""
        task, line = self._create_old_task(self.project)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.env["account.analytic.line"].create({
                "name": "New work", "unit_amount": 1.0, "task_id": task.id,
                "employee_id": self.strict_employee.id,
            })

    def test_copied_hours_are_checked(self):
        task, line = self._create_old_task(self.project)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            line.copy()
