from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestTimerClassification(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(
            cls.env,
            login="timer_classification",
            groups="base.group_user,hr_timesheet.group_hr_timesheet_user",
        )
        cls.employee = cls.env["hr.employee"].create({
            "name": "Timer classification",
            "user_id": cls.user.id,
            "company_id": cls.env.company.id,
        })
        cls.project = cls.env["project.project"].create({
            "name": "Timer classification",
            "allow_timesheets": True,
            "privacy_visibility": "employees",
        })
        cls.hour_type = cls.env.ref(
            "timesheet_activity_management.hour_type_support")

    def _wizard_form(self, line=None):
        Switch = self.env["hr.timesheet.switch"].with_user(self.user)
        if line:
            Switch = Switch.with_context(
                active_model="account.analytic.line", active_id=line.id)
        form = Form(Switch)
        form.name = "Timer work"
        form.date_time = fields.Datetime.now() - timedelta(hours=1)
        form.project_id = self.project
        return form

    def _start(self, form):
        form.save().action_switch()
        return self.env["account.analytic.line"].search([
            ("employee_id", "=", self.employee.id), ("unit_amount", "=", 0),
        ])

    def test_company_without_check(self):
        self.env.company.require_hour_classification = False
        line = self._start(self._wizard_form())
        line.with_user(self.user).button_end_work()
        self.assertTrue(line.unit_amount)
        self.assertFalse(line.hour_type_id)
        self.assertFalse(line.activity_date)

    def test_resume_ignores_hidden_archived_type(self):
        self.env.company.require_hour_classification = False
        origin = self.env["account.analytic.line"].create({
            "name": "Old work",
            "project_id": self.project.id,
            "employee_id": self.employee.id,
            "unit_amount": 1.0,
            "hour_type_id": self.hour_type.id,
            "activity_date": fields.Date.today(),
        })
        self.hour_type.active = False
        line = self._start(self._wizard_form(origin))
        self.assertFalse(line.hour_type_id)
        self.assertEqual(origin.hour_type_id, self.hour_type)

    def test_company_with_check(self):
        self.env.company.require_hour_classification = True
        with self.assertRaisesRegex(AssertionError, "hour_type_id is a required"):
            self._wizard_form().save()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.env["hr.timesheet.switch"].with_user(self.user).create({
                "name": "Timer work", "project_id": self.project.id,
            })
        form = self._wizard_form()
        form.hour_type_id = self.hour_type
        line = self._start(form)
        line.with_user(self.user).button_end_work()
        self.assertEqual(line.hour_type_id, self.hour_type)
        self.assertTrue(line.activity_date)

    def test_rpa_project(self):
        self.env.company.require_hour_classification = True
        rpa_project = self.project.copy({
            "name": "Timer RPA", "is_rpa_project": True})
        form = self._wizard_form()
        self.assertTrue(form.hour_classification_required)
        form.project_id = rpa_project
        self.assertFalse(form.hour_classification_required)
        line = self._start(form)
        line.with_user(self.user).button_end_work()
        self.assertTrue(line.unit_amount)
        self.assertFalse(line.hour_type_id)

        form = self._wizard_form(line)
        form.project_id = rpa_project
        self.assertFalse(form.hour_classification_required)
        self.assertFalse(self._start(form).hour_type_id)

    def test_resuming_in_an_odoo_project_requires_classification(self):
        self.env.company.require_hour_classification = True
        origin = self.env["account.analytic.line"].create({
            "name": "RPA work",
            "project_id": self.project.copy({
                "name": "Timer RPA", "is_rpa_project": True}).id,
            "employee_id": self.employee.id,
            "unit_amount": 1.0,
        })
        form = self._wizard_form(origin)
        self.assertTrue(form.hour_classification_required)
