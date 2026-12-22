from datetime import datetime, time, timedelta

from dateutil.relativedelta import relativedelta
from pytz import timezone, utc

from odoo import api, fields, models

class Employee(models.Model):
    _inherit = 'hr.employee'

    vacation_days = fields.Integer(
        string="Vacation Days",
        store=True
    )

    legajo = fields.Integer(string="Legajo")

    def _get_holidays_company_ids(self):
        self.ensure_one()
        if "company_ids" in self._fields and self.company_ids:
            return self.company_ids
        return self.company_id

    def _get_holidays_reference_company(self):
        self.ensure_one()
        if self.company_id:
            return self.company_id
        return self._get_holidays_company_ids()[:1]

    def _is_holidays_company_allowed(self, company):
        self.ensure_one()
        return bool(company and company in self._get_holidays_company_ids())

    def _get_vacation_holiday_dates(self, date_start, date_end):
        """Return the set of holiday dates that apply to the employee.

        Combines the public holidays of Time Off (resource.calendar.leaves
        without resource) and the holidays calendar of Timesheets
        (calendar.holidays.timesheets), filtered by the employee company and
        working calendar.
        """
        self.ensure_one()
        date_start = fields.Date.to_date(date_start)
        date_end = fields.Date.to_date(date_end)
        company = self._get_holidays_reference_company()
        company_ids = [False] + company.ids
        holidays = set()

        def add_range(first_day, last_day):
            day = max(first_day, date_start)
            last_day = min(last_day, date_end)
            while day <= last_day:
                holidays.add(day)
                day += timedelta(days=1)

        # Holidays are loaded per company/calendar, so read them in the
        # calendar timezone rather than the employee's own timezone.
        tz = timezone(self.resource_calendar_id.tz or self.tz or "UTC")
        public_holidays = self.env["resource.calendar.leaves"].sudo().search([
            ("resource_id", "=", False),
            ("company_id", "in", company_ids),
            ("calendar_id", "in", [False] + self.resource_calendar_id.ids),
            ("date_from", "<", datetime.combine(date_end + timedelta(days=2), time.min)),
            ("date_to", ">", datetime.combine(date_start - timedelta(days=1), time.min)),
        ])
        for holiday in public_holidays:
            local_from = utc.localize(holiday.date_from).astimezone(tz).date()
            local_to = utc.localize(holiday.date_to).astimezone(tz).date()
            add_range(local_from, local_to)

        timesheet_holidays = self.env["calendar.holidays.timesheets"].sudo().search([
            ("company_id", "in", company_ids),
            ("start_date", "<=", date_end),
            ("end_date", ">=", date_start),
        ])
        for holiday in timesheet_holidays:
            applies = (
                holiday.type == "holiday"
                or (holiday.type == "non_working_day" and holiday.is_holiday)
                or (
                    holiday.type == "special_holiday"
                    and self.job_id
                    and self.job_id in holiday.jobs_ids
                )
            )
            if applies:
                add_range(holiday.start_date, max(holiday.start_date, holiday.end_date))
        return holidays

    def _get_vacation_working_weekdays(self):
        self.ensure_one()
        attendances = self.resource_calendar_id.attendance_ids
        weekdays = {int(day) for day in attendances.mapped("dayofweek")}
        return weekdays or {0, 1, 2, 3, 4}

    def _is_vacation_working_day(self, day, holidays, working_weekdays=None):
        self.ensure_one()
        if working_weekdays is None:
            working_weekdays = self._get_vacation_working_weekdays()
        return day not in holidays and day.weekday() in working_weekdays

    @api.model
    def update_vacation_days(self):
        today = fields.Date.today()
        employees = self.search([])
        for employee in employees:
            if employee.is_active and employee.contract_id:
                if not employee.contract_id.date_end:
                    start_date = employee.contract_id.date_start
                    if start_date:
                        years_of_service = relativedelta(today, start_date).years
                        if years_of_service < 5:
                            employee.vacation_days = 14
                        elif 5 <= years_of_service < 10:
                            employee.vacation_days = 21
                        elif 10 <= years_of_service < 20:
                            employee.vacation_days = 28
                        else:
                            employee.vacation_days = 35
                    else:
                        employee.vacation_days = 0
                else:
                    employee.vacation_days = 0
            else:
                employee.vacation_days = 0

class EmployeePublic(models.Model):
    _inherit = 'hr.employee.public'

    legajo = fields.Integer(string="Legajo")
    partner = fields.Many2one('res.partner', string="Partner")
    entry_date = fields.Date(string="Entry Date", required=True)
    exit_date = fields.Date(string="Exit Date")
    is_active = fields.Boolean('Active Employee?', compute='_compute_is_active', store=True, default=True)
    vacation_days = fields.Integer(
        string="Vacation Days",
        store=True
    )
