from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestReclassifyClassification(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(
            cls.env,
            login="reclassify_classification",
            groups="base.group_user,hr_timesheet.group_hr_timesheet_user",
        )
        cls.employee = cls.env["hr.employee"].create({
            "name": "Reclassify classification",
            "user_id": cls.user.id,
            "company_id": cls.env.company.id,
        })
        cls.project = cls.env["project.project"].create({
            "name": "Reclassify classification",
            "allow_timesheets": True,
            "privacy_visibility": "employees",
        })
        cls.hour_type = cls.env.ref(
            "timesheet_activity_management.hour_type_support")
        cls.other_project = cls.project.copy({"name": "Reclassify target"})
        cls.sheet = cls.env["timesheet.sige"].create({
            "employee_id": cls.employee.id,
        })
        cls.classification = {
            "hour_type_id": cls.hour_type.id,
            "activity_date": cls.sheet.start_of_period,
        }
        cls.line = cls.env["account.analytic.line"].create(dict(
            cls.classification,
            name="Work",
            project_id=cls.project.id,
            timesheet_id=cls.sheet.id,
            unit_amount=2.0,
        ))

    def _wizard(self, **classification):
        return self.env["timesheet.reclassify.wizard"].with_context(
            active_id=self.sheet.id,
        ).create({
            "reclassify_ids": [
                (0, 0, dict(classification, **{
                    "project_id": self.project.id,
                    "name": "Work",
                    "unit_amount": 2.0,
                    "unit_amount_reclassify": 1.0,
                    "analytic_line": self.line.id,
                })),
                (0, 0, dict(classification, **{
                    "project_id": self.other_project.id,
                    "name": "Moved work",
                    "unit_amount_reclassify": 1.0,
                })),
            ],
        })

    def _process(self, wizard):
        wizard.reclassify()
        request = self.env["timesheet.reclassify"].search([
            ("ticket_id", "=", self.sheet.id),
        ])
        request.state = "done"
        self.assertEqual(self.line.unit_amount, 1.0)
        return self.sheet.timesheet_ids - self.line

    def test_selecting_a_line_is_an_onchange(self):
        Wizard = self.env["timesheet.reclassify.wizard"]
        self.assertIn("reclassify_id", Wizard._onchange_methods)

    def test_company_without_check(self):
        self.env.company.require_hour_classification = False
        wizard = self._wizard()
        self.assertFalse(wizard.show_hour_classification)
        new_line = self._process(wizard)
        self.assertFalse(new_line.hour_type_id)
        self.assertEqual(self.line.hour_type_id, self.hour_type)
        self.assertEqual(self.line.activity_date, self.sheet.start_of_period)

    def test_company_with_check(self):
        self.env.company.require_hour_classification = True
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._wizard()
        wizard = self._wizard(**self.classification)
        self.assertTrue(wizard.show_hour_classification)
        new_line = self._process(wizard)
        self.assertEqual(new_line.hour_type_id, self.hour_type)
        self.assertEqual(new_line.activity_date, self.sheet.start_of_period)

    def _mixed_wizard(self, origin, target):
        """Asistente con la clasificación de cada línea por separado."""
        return self.env["timesheet.reclassify.wizard"].with_context(
            active_id=self.sheet.id,
        ).create({
            "reclassify_ids": [
                (0, 0, dict(origin, **{
                    "project_id": self.project.id,
                    "name": "Work",
                    "unit_amount": 2.0,
                    "unit_amount_reclassify": 1.0,
                    "analytic_line": self.line.id,
                })),
                (0, 0, dict(target, **{
                    "project_id": self.other_project.id,
                    "name": "Moved work",
                    "unit_amount_reclassify": 1.0,
                })),
            ],
        })

    def test_moving_hours_to_rpa_project(self):
        self.env.company.require_hour_classification = True
        self.other_project.is_rpa_project = True
        wizard = self._mixed_wizard(self.classification, {})
        self.assertTrue(wizard.show_hour_classification)
        new_line = self._process(wizard)
        self.assertEqual(new_line.project_id, self.other_project)
        self.assertFalse(new_line.hour_type_id)
        self.assertEqual(self.line.hour_type_id, self.hour_type)

    def test_old_hours_can_be_reclassified_without_classification(self):
        self.line.write({"hour_type_id": False, "activity_date": False})
        self.env.company.require_hour_classification = True
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._mixed_wizard({}, {})
        new_line = self._process(
            self._mixed_wizard({}, self.classification))
        self.assertEqual(new_line.hour_type_id, self.hour_type)
        self.assertFalse(self.line.hour_type_id)

    def test_moving_hours_from_rpa_project(self):
        self.env.company.require_hour_classification = True
        self.project.is_rpa_project = True
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._mixed_wizard({}, {})
        new_line = self._process(
            self._mixed_wizard({}, self.classification))
        self.assertEqual(new_line.hour_type_id, self.hour_type)
        # La línea existente conserva los datos que ya tenía.
        self.assertEqual(self.line.hour_type_id, self.hour_type)

    def test_request_between_rpa_projects_hides_classification(self):
        self.env.company.require_hour_classification = True
        (self.project | self.other_project).write({"is_rpa_project": True})
        wizard = self._mixed_wizard({}, {})
        self.assertFalse(wizard.show_hour_classification)
        wizard.reclassify()
        request = self.env["timesheet.reclassify"].search([
            ("ticket_id", "=", self.sheet.id)])
        self.assertFalse(request.show_hour_classification)
