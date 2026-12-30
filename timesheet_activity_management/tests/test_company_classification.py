import json

from lxml import etree

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged
from odoo.tools.safe_eval import safe_eval

from .common import ClassificationCommon


@tagged("post_install", "-at_install")
class TestCompanyClassification(ClassificationCommon):
    def _show_on_task(self, user):
        return self.task.with_user(user).show_hour_classification

    def test_check_is_disabled_by_default(self):
        default = self.env["res.company"].default_get(
            ["require_hour_classification"])
        self.assertFalse(default.get("require_hour_classification"))

    def test_employee_company_rules_over_project_company(self):
        line = self._create_line(self.free_employee)
        self.assertEqual(line.company_id, self.strict)
        self.assertFalse(line.hour_type_id)
        free_project = self.env["project.project"].create({
            "name": "Free company project",
            "allow_timesheets": True,
            "company_id": self.free.id,
        })
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._create_line(self.strict_employee, project_id=free_project.id)

    def test_strict_company_requires_both_fields(self):
        for missing in ("hour_type_id", "activity_date"):
            values = self._classification()
            values.pop(missing)
            with self.subTest(missing=missing):
                with self.assertRaises(ValidationError), self.env.cr.savepoint():
                    self._create_line(self.strict_employee, **values)

    def test_classified_line_keeps_data_when_check_is_disabled(self):
        line = self._create_line(self.free_employee, **self._classification())
        line.write({"unit_amount": 2.0, "name": "/"})
        self.assertEqual(line.hour_type_id, self.hour_type)
        self.assertEqual(line.activity_date, fields.Date.today())

    def test_list_columns_follow_active_company(self):
        Line = self.env["account.analytic.line"]
        view_id = self.env.ref("hr_timesheet.hr_timesheet_line_tree").id
        for company, hidden in ((self.strict, False), (self.free, True)):
            arch = etree.XML(Line.with_company(company).fields_view_get(
                view_id=view_id, view_type="tree")["arch"])
            for name in ("activity_date", "hour_type_id"):
                with self.subTest(company=company.name, field=name):
                    node = arch.find(".//field[@name='%s']" % name)
                    modifiers = json.loads(node.get("modifiers") or "{}")
                    self.assertEqual(
                        bool(modifiers.get("column_invisible")), hidden)

    def test_pending_report_excludes_companies_without_check(self):
        self.strict.require_hour_classification = False
        lines = self._create_line(self.strict_employee)
        lines |= self._create_line(self.free_employee)
        self.strict.require_hour_classification = True
        lines.flush()
        self.strict.flush()
        action = self.env.ref(
            "timesheet_activity_management.action_management_hours_pending")
        domain = safe_eval(action.domain) + [("id", "in", lines.ids)]
        pending = self.env["timesheet.management.report"].search(domain)
        self.assertEqual(pending.employee_id, self.strict_employee)

    def test_new_records_start_with_the_right_visibility(self):
        for user, expected in ((self.strict_user, True), (self.free_user, False)):
            user_env = self.env(user=user, context=dict(
                self.env.context, default_project_id=self.project.id))
            with self.subTest(user=user.login):
                line = user_env["account.analytic.line"].default_get(
                    ["hour_classification_required"])
                self.assertEqual(line["hour_classification_required"], expected)
                task = user_env["project.task"].default_get(
                    ["show_hour_classification"])
                self.assertEqual(task["show_hour_classification"], expected)
        line = self.env(user=self.strict_user)[
            "account.analytic.line"].default_get(["hour_classification_required"])
        self.assertFalse(line["hour_classification_required"])

    def test_task_visibility(self):
        self.assertTrue(self._show_on_task(self.strict_user))
        self.assertFalse(self._show_on_task(self.free_user))
        self.assertFalse(self._show_on_task(self.approver))
        self._create_line(
            self.strict_employee, task_id=self.task.id, **self._classification())
        self.assertFalse(self._show_on_task(self.free_user))
        self.assertTrue(self._show_on_task(self.approver))

    def test_task_form(self):
        form = Form(self.task.with_user(self.free_user))
        with form.timesheet_ids.new() as line:
            line.employee_id = self.free_employee
            line.name = "Free work"
            line.unit_amount = 1.0
        form.save()
        self.assertEqual(self.task.timesheet_ids.employee_id, self.free_employee)

        form = Form(self.task.with_user(self.strict_user))
        with self.assertRaisesRegex(AssertionError, "is a required field"):
            with form.timesheet_ids.new() as line:
                line.employee_id = self.strict_employee
                line.name = "Strict work"
                line.unit_amount = 1.0

    def test_approver_sees_columns_after_adding_strict_employee(self):
        form = Form(self.task.with_user(self.approver))
        self.assertFalse(form.show_hour_classification)
        with form.timesheet_ids.new() as line:
            line.employee_id = self.strict_employee
            line.name = "Strict work"
            line.unit_amount = 1.0
        self.assertTrue(form.show_hour_classification)

    def test_sheet_follows_its_employee(self):
        for employee, expected in (
            (self.strict_employee, True), (self.free_employee, False),
        ):
            sheet = self.env["timesheet.sige"].create({
                "employee_id": employee.id,
            })
            self.assertFalse(sheet.show_hour_classification)
            self._create_line(
                employee, timesheet_id=sheet.id, hour_type_id=self.hour_type.id,
                activity_date=sheet.start_of_period)
            self.assertEqual(sheet.show_hour_classification, expected)
