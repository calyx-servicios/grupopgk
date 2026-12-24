import json

from lxml import etree

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install")
class TestCompanyClassification(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # partner_identification_required, si está instalado, exige CUIT.
        cls.env = cls.env(context=dict(
            cls.env.context, partner_identification_required_skip=True))
        cls.strict = cls.env.company
        cls.strict.require_hour_classification = True
        Company = cls.env["res.company"]
        cls.free = Company.search(
            [("id", "!=", cls.strict.id)], limit=1,
        ) or Company.create({"name": "Free company"})
        cls.free.require_hour_classification = False
        groups = "base.group_user,project.group_project_user,%s"
        user_group = "hr_timesheet.group_hr_timesheet_user"
        approver_group = "hr_timesheet.group_hr_timesheet_approver"
        cls.strict_user, cls.strict_employee = cls._create_user(
            "strict", cls.strict, groups % user_group)
        cls.free_user, cls.free_employee = cls._create_user(
            "free", cls.free, groups % user_group)
        cls.approver, cls.approver_employee = cls._create_user(
            "approver", cls.free, groups % approver_group)
        cls.project = cls.env["project.project"].create({
            "name": "Classification project",
            "allow_timesheets": True,
            "privacy_visibility": "employees",
            "company_id": cls.strict.id,
        })
        cls.task = cls.env["project.task"].create({
            "name": "Classification task",
            "description": "<p>Context and scope</p>",
            "project_id": cls.project.id,
        })
        cls.hour_type = cls.env.ref(
            "timesheet_activity_management.hour_type_management")

    @classmethod
    def _create_user(cls, name, company, groups):
        user = new_test_user(
            cls.env,
            login="classification_%s" % name,
            groups=groups,
            company_id=company.id,
            company_ids=[(6, 0, (cls.strict | cls.free).ids)],
        )
        employee = cls.env["hr.employee"].create({
            "name": "Classification %s" % name,
            "user_id": user.id,
            "company_id": company.id,
        })
        return user, employee

    def _create_line(self, employee, **values):
        return self.env["account.analytic.line"].create(dict({
            "name": "Work",
            "project_id": self.project.id,
            "employee_id": employee.id,
            "unit_amount": 1.0,
        }, **values))

    def _classification(self):
        return {
            "hour_type_id": self.hour_type.id,
            "activity_date": fields.Date.today(),
        }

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
            user_env = self.env(user=user)
            with self.subTest(user=user.login):
                line = user_env["account.analytic.line"].default_get(
                    ["hour_classification_required"])
                self.assertEqual(line["hour_classification_required"], expected)
                task = user_env["project.task"].default_get(
                    ["show_hour_classification"])
                self.assertEqual(task["show_hour_classification"], expected)
                sheet = user_env["timesheet.sige"].default_get(
                    ["show_hour_classification"])
                self.assertEqual(sheet["show_hour_classification"], expected)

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
        Sheet = self.env["timesheet.sige"]
        self.assertTrue(Sheet.create({
            "employee_id": self.strict_employee.id,
        }).show_hour_classification)
        self.assertFalse(Sheet.create({
            "employee_id": self.free_employee.id,
        }).show_hour_classification)
