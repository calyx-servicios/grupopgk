from odoo import fields
from odoo.tests import TransactionCase, new_test_user


class ClassificationCommon(TransactionCase):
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
