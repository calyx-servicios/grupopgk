from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestHelpdeskTicketTimesheet(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.require_hour_classification = True
        cls.user = new_test_user(
            cls.env,
            login="helpdesk_activity_user",
            groups=(
                "base.group_user,"
                "hr_timesheet.group_hr_timesheet_user,"
                "helpdesk_mgmt.group_helpdesk_user"
            ),
        )
        cls.env["hr.employee"].create({
            "name": "Helpdesk activity employee",
            "user_id": cls.user.id,
            "company_id": cls.env.company.id,
        })
        cls.project = cls.env["project.project"].create({
            "name": "Helpdesk activity project",
            "allow_timesheets": True,
            "privacy_visibility": "employees",
        })
        cls.team = cls.env["helpdesk.ticket.team"].create({
            "name": "Helpdesk activity team",
            "allow_timesheet": True,
            "default_project_id": cls.project.id,
            "user_ids": [(4, cls.user.id)],
        })
        cls.ticket = cls.env["helpdesk.ticket"].create({
            "name": "Helpdesk activity ticket",
            "description": "Ticket for activity classification",
            "team_id": cls.team.id,
            "project_id": cls.project.id,
        })
        cls.management_type = cls.env.ref(
            "timesheet_activity_management.hour_type_management"
        )
        cls.support_type = cls.env.ref(
            "timesheet_activity_management.hour_type_support"
        )

    def _ticket_form(self):
        return Form(self.ticket.with_user(self.user))

    def _fill_line(self, line, **overrides):
        values = {
            "date_time": fields.Datetime.now(),
            "user_id": self.user,
            "activity_date": fields.Date.today(),
            "hour_type_id": self.support_type,
            "name": "Soporte al cliente",
            "unit_amount": 1.5,
        }
        values.update(overrides)
        for field_name, value in values.items():
            setattr(line, field_name, value)

    def test_ticket_line_saves_with_type_and_activity_date(self):
        ticket_form = self._ticket_form()
        with ticket_form.timesheet_ids.new() as line:
            self._fill_line(line)
        ticket_form.save()
        timesheet = self.ticket.timesheet_ids
        self.assertEqual(len(timesheet), 1)
        self.assertEqual(timesheet.hour_type_id, self.support_type)
        self.assertEqual(timesheet.activity_date, fields.Date.today())
        self.assertEqual(timesheet.project_id, self.project)

    def test_ticket_line_requires_hour_type(self):
        ticket_form = self._ticket_form()
        with self.assertRaisesRegex(AssertionError, "^hour_type_id is a required field"):
            with ticket_form.timesheet_ids.new() as line:
                self._fill_line(line, hour_type_id=self.env["timesheet.hour.type"])

    def test_ticket_line_requires_activity_date(self):
        ticket_form = self._ticket_form()
        with self.assertRaisesRegex(AssertionError, "^activity_date is a required field"):
            with ticket_form.timesheet_ids.new() as line:
                self._fill_line(line, activity_date=False)

    def test_management_type_requires_description(self):
        ticket_form = self._ticket_form()
        with self.assertRaisesRegex(AssertionError, "^name is a required field"):
            with ticket_form.timesheet_ids.new() as line:
                self._fill_line(
                    line,
                    hour_type_id=self.management_type,
                    name=False,
                )

    def test_support_type_allows_empty_description(self):
        ticket_form = self._ticket_form()
        with ticket_form.timesheet_ids.new() as line:
            self._fill_line(line, name=False)
        ticket_form.save()
        self.assertEqual(self.ticket.timesheet_ids.hour_type_id, self.support_type)

    def test_ticket_line_form_shows_activity_fields(self):
        view = self.env["helpdesk.ticket"].with_user(self.user).fields_view_get(
            view_type="form",
        )
        subviews = view["fields"]["timesheet_ids"]["views"]
        for view_type in ("tree", "form"):
            with self.subTest(view_type=view_type):
                fields_in_view = subviews[view_type]["fields"]
                self.assertIn("activity_date", fields_in_view)
                self.assertIn("hour_type_id", fields_in_view)

    def test_rpa_project_saves_without_classification(self):
        self.project.is_rpa_project = True
        ticket_form = self._ticket_form()
        self.assertFalse(ticket_form.show_hour_classification)
        with ticket_form.timesheet_ids.new() as line:
            line.date_time = fields.Datetime.now()
            line.user_id = self.user
            line.name = "Soporte al cliente"
            line.unit_amount = 1.5
        self.assertFalse(ticket_form.show_hour_classification)
        ticket_form.save()
        self.assertEqual(self.ticket.timesheet_ids.project_id, self.project)
        self.assertFalse(self.ticket.timesheet_ids.hour_type_id)

    def test_company_without_check_saves_without_classification(self):
        self.env.company.require_hour_classification = False
        ticket_form = self._ticket_form()
        self.assertFalse(ticket_form.show_hour_classification)
        with ticket_form.timesheet_ids.new() as line:
            line.date_time = fields.Datetime.now()
            line.user_id = self.user
            line.name = "Soporte al cliente"
            line.unit_amount = 1.5
        ticket_form.save()
        timesheet = self.ticket.timesheet_ids
        self.assertEqual(timesheet.unit_amount, 1.5)
        self.assertFalse(timesheet.hour_type_id)
        self.assertFalse(timesheet.activity_date)

    def _create_old_line(self):
        """Hora cargada antes de que se exigiera clasificar."""
        self.env.company.require_hour_classification = False
        line = self.env["account.analytic.line"].create({
            "name": "Soporte al cliente",
            "date_time": fields.Datetime.now(),
            "ticket_id": self.ticket.id,
            "project_id": self.ticket.project_id.id,
            "employee_id": self.user.employee_ids.id,
            "user_id": self.user.id,
            "unit_amount": 1.0,
        })
        self.env.company.require_hour_classification = True
        line.invalidate_cache()
        return line

    def test_project_change_accepts_old_hours(self):
        odoo_project = self.project.copy({
            "name": "Helpdesk Odoo", "is_odoo_project": True})
        rpa_project = self.project.copy({
            "name": "Helpdesk RPA", "is_rpa_project": True})
        line = self._create_old_line()
        for target in (odoo_project, rpa_project, odoo_project):
            with self.subTest(target=target.name):
                self.ticket.with_user(self.user).write({
                    "project_id": target.id})
                self.assertEqual(line.project_id, target)
                self.assertFalse(line.hour_type_id)
                self.assertFalse(line.activity_date)

    def test_project_change_from_the_form(self):
        target = self.project.copy({"name": "Helpdesk target"})
        line = self._create_old_line()
        ticket_form = self._ticket_form()
        ticket_form.project_id = target
        ticket_form.save()
        self.assertEqual(line.project_id, target)

    def test_project_change_by_approver(self):
        target = self.project.copy({"name": "Helpdesk target"})
        line = self._create_old_line()
        approver = new_test_user(
            self.env, login="helpdesk_activity_approver",
            groups=(
                "base.group_user,"
                "hr_timesheet.group_hr_timesheet_approver,"
                "helpdesk_mgmt.group_helpdesk_manager"
            ),
        )
        self.ticket.with_user(approver).write({"project_id": target.id})
        self.assertEqual(line.project_id, target)

    def test_old_hours_can_be_edited_with_the_project(self):
        target = self.project.copy({"name": "Helpdesk target"})
        line = self._create_old_line()
        ticket_form = self._ticket_form()
        ticket_form.project_id = target
        with ticket_form.timesheet_ids.edit(0) as line_form:
            line_form.unit_amount = 2.0
        ticket_form.save()
        self.assertEqual(line.unit_amount, 2.0)
        self.assertEqual(line.project_id, target)

    def test_new_hours_are_checked_when_the_project_changes(self):
        target = self.project.copy({"name": "Helpdesk target"})
        self._create_old_line()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.ticket.with_user(self.user).write({
                "project_id": target.id,
                "timesheet_ids": [(0, 0, {
                    "name": "Nueva", "unit_amount": 1.0,
                    "project_id": target.id, "user_id": self.user.id,
                    "date_time": fields.Datetime.now(),
                })],
            })
