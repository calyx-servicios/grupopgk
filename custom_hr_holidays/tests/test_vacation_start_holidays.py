from datetime import date, timedelta

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("custom_hr_holidays", "post_install", "-at_install")
class TestVacationStartHolidays(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env["res.company"].search(
            [("id", "!=", cls.company.id)], limit=1
        )
        cls.employee_user = new_test_user(
            cls.env,
            login="vac_employee",
            groups="base.group_user",
            company_id=cls.company.id,
            company_ids=[(6, 0, cls.company.ids)],
        )
        cls.manager_user = cls.env.ref("base.user_admin")
        cls.manager_user.groups_id |= cls.env.ref("hr_holidays.group_hr_holidays_manager")
        cls.employee = cls.env["hr.employee"].create({
            "name": "Empleado Vacaciones",
            "company_id": cls.company.id,
            "user_id": cls.employee_user.id,
            "tz": "America/Argentina/Buenos_Aires",
        })
        cls.employee.resource_calendar_id.tz = "America/Argentina/Buenos_Aires"
        cls.vacation_type = cls.env["hr.leave.type"].create({
            "name": "Vacaciones (calyx)",
            "time_type": "other",
            "assign_start_date": "monday",
            "consecutive_days": True,
            "requires_allocation": "yes",
            "leave_validation_type": "hr",
            "company_id": cls.company.id,
        })
        cls.sick_type = cls.env["hr.leave.type"].create({
            "name": "Licencia por enfermedad",
            "time_type": "leave",
            "requires_allocation": "no",
            "leave_validation_type": "hr",
            "company_id": cls.company.id,
        })
        cls.env["hr.leave.allocation"].create({
            "name": "Vacaciones 2027",
            "employee_id": cls.employee.id,
            "holiday_status_id": cls.vacation_type.id,
            "number_of_days": 14,
            "state": "validate",
            "date_from": "2027-01-01",
            "date_to": "2027-12-31",
        })

    def _add_public_holiday(self, day, company=None):
        # Feriado de Ausencias, de 00:00 a 23:59 hora de Buenos Aires (UTC-3).
        company = company or self.company
        holiday = self.env["resource.calendar.leaves"].create({
            "name": "Feriado",
            "date_from": "%s 03:00:00" % day,
            "date_to": "%s 02:59:00" % (day + timedelta(days=1)),
        })
        # company_id is computed from the environment on create.
        holiday.company_id = company
        return holiday

    def _add_timesheet_holiday(self, day, company=None):
        return self.env["calendar.holidays.timesheets"].create({
            "name": "Feriado",
            "company_id": (company or self.company).id,
            "start_date": day,
            "end_date": day,
            "type": "holiday",
        })

    def assertStartError(self, pattern, func, *args, **kwargs):
        # assertRaises rolls back to a savepoint, so the failed leave is discarded.
        with self.assertRaises(ValidationError) as error:
            func(*args, **kwargs)
        self.assertRegex(str(error.exception), pattern)

    def _add_carnival(self):
        self._add_public_holiday(date(2027, 2, 8))
        self._add_public_holiday(date(2027, 2, 9))

    def _create_leave(self, start, days=7, user=None, leave_type=None):
        end = start + timedelta(days=days - 1)
        return self.env["hr.leave"].with_user(user or self.employee_user).create({
            "name": "Vacaciones",
            "holiday_type": "employee",
            "employee_id": self.employee.id,
            "holiday_status_id": (leave_type or self.vacation_type).id,
            "request_date_from": start,
            "request_date_to": end,
            "date_from": "%s 11:00:00" % start,
            "date_to": "%s 20:00:00" % end,
            "number_of_days": days,
        })

    def test_cannot_start_on_configured_day_holiday(self):
        self._add_carnival()
        self.assertStartError("10/02/2027", self._create_leave, date(2027, 2, 8))

    def test_cannot_start_on_second_consecutive_holiday(self):
        self._add_carnival()
        self.assertStartError("feriado", self._create_leave, date(2027, 2, 9))

    def test_starts_next_working_day_after_consecutive_holidays(self):
        self._add_carnival()
        leave = self._create_leave(date(2027, 2, 10))
        self.assertEqual(leave.number_of_days, 7)

    def test_regular_week_keeps_weekday_rule(self):
        self._add_carnival()
        self._create_leave(date(2027, 2, 15))
        self.assertStartError("lunes|monday", self._create_leave, date(2027, 3, 2))

    def test_manager_only_holiday_rule(self):
        self._add_carnival()
        self.assertStartError("feriado", self._create_leave, date(2027, 2, 8), user=self.manager_user)
        leave = self._create_leave(date(2027, 3, 4), days=5, user=self.manager_user)
        self.assertTrue(leave)

    def test_timesheet_holiday_blocks_start(self):
        self._add_timesheet_holiday(date(2027, 3, 1))
        self.assertStartError("02/03/2027", self._create_leave, date(2027, 3, 1))
        self._create_leave(date(2027, 3, 2))

    def test_other_company_holiday_is_ignored(self):
        self._add_public_holiday(date(2027, 3, 1), company=self.other_company)
        self._add_timesheet_holiday(date(2027, 3, 1), company=self.other_company)
        leave = self._create_leave(date(2027, 3, 1))
        self.assertTrue(leave)

    def test_approval_checks_holidays_loaded_later(self):
        leave = self._create_leave(date(2027, 2, 8))
        self._add_carnival()
        self.assertStartError("feriado", leave.with_user(self.manager_user).action_approve)

    def test_editing_start_to_holiday_is_blocked(self):
        self._add_carnival()
        leave = self._create_leave(date(2027, 2, 10))
        self.assertStartError(
            "feriado",
            leave.with_user(self.manager_user).write,
            {"request_date_from": date(2027, 2, 9), "date_from": "2027-02-09 11:00:00"},
        )

    def test_other_leave_types_are_not_affected(self):
        self._add_carnival()
        leave = self._create_leave(
            date(2027, 2, 8), days=2, user=self.manager_user, leave_type=self.sick_type
        )
        self.assertTrue(leave)

    def test_previous_period_allocation_does_not_block(self):
        self.env["hr.leave.allocation"].create({
            "name": "Vacaciones 2026",
            "employee_id": self.employee.id,
            "holiday_status_id": self.vacation_type.id,
            "number_of_days": 14,
            "state": "validate",
            "date_from": "2025-10-01",
            "date_to": "2026-12-31",
        })
        self._add_carnival()
        leave = self._create_leave(date(2027, 2, 10))
        self.assertEqual(leave.number_of_days, 7)
        self.assertStartError("rango de fechas", self._create_leave, date(2028, 1, 3))
