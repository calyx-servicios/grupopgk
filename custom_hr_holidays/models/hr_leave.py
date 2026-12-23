from odoo import fields, models, api, _
from odoo.exceptions import ValidationError, UserError
from odoo.tools import float_compare
import calendar
from datetime import timedelta, datetime, date
from dateutil.relativedelta import relativedelta
from pytz import timezone, utc

WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
# Ventana de búsqueda de feriados alrededor de la fecha de inicio.
MAX_HOLIDAY_LOOKUP_DAYS = 14


class HrLeave(models.Model):
    _inherit = "hr.leave"

    job_id = fields.Many2one(
        "hr.job",
        related="employee_id.job_id",
        string="Job Position",
        readonly=True,
        store=True,
        tracking=True,
    )

    days_remaining = fields.Float(
        compute="_compute_days_remaining", string="Days Remaining"
    )

    today = fields.Date(
        string="Today", default=lambda self: fields.Date.today(), readonly=True
    )

    @api.depends("holiday_status_id", "employee_id", "date_from")
    def _compute_days_remaining(self):
        for leave in self:
            if not leave.holiday_status_id or not leave.employee_id:
                leave.days_remaining = 0.0
                continue

            balance_date = fields.Date.to_date(leave.date_from) or fields.Date.context_today(leave)
            metrics = leave.holiday_status_id._get_employee_balance_metrics(
                leave.employee_id.id, balance_date
            )
            leave.days_remaining = metrics["virtual_remaining_leaves"]

    @api.constrains("state", "number_of_days", "holiday_status_id")
    def _check_holidays(self):
        # Override: refusing/cancelling only frees up days, so it must never be
        # blocked by a balance shortage caused by unrelated over-allocation.
        mapped_days = self.holiday_status_id.get_employees_days((self.employee_id | self.sudo().employee_ids).ids)
        for holiday in self:
            if holiday.state in ('refuse', 'cancel'):
                continue
            if holiday.holiday_type != 'employee'\
                    or not holiday.employee_id and not holiday.employee_ids\
                    or holiday.holiday_status_id.requires_allocation == 'no':
                continue
            if holiday.employee_id:
                leave_days = mapped_days[holiday.employee_id.id][holiday.holiday_status_id.id]
                if float_compare(leave_days['remaining_leaves'], 0, precision_digits=2) == -1\
                        or float_compare(leave_days['virtual_remaining_leaves'], 0, precision_digits=2) == -1:
                    raise ValidationError(_('The number of remaining time off is not sufficient for this time off type.\n'
                                            'Please also check the time off waiting for validation.'))
            else:
                unallocated_employees = []
                for employee in holiday.employee_ids:
                    leave_days = mapped_days[employee.id][holiday.holiday_status_id.id]
                    if float_compare(leave_days['remaining_leaves'], holiday.number_of_days, precision_digits=2) == -1\
                            or float_compare(leave_days['virtual_remaining_leaves'], holiday.number_of_days, precision_digits=2) == -1:
                        unallocated_employees.append(employee.name)
                if unallocated_employees:
                    raise ValidationError(_('The number of remaining time off is not sufficient for this time off type.\n'
                                            'Please also check the time off waiting for validation.')
                                        + _('\nThe employees that lack allocation days are:\n%s',
                                            (', '.join(unallocated_employees))))

    @api.depends("date_from", "date_to", "employee_id")
    def _compute_number_of_days(self):
        super(HrLeave, self)._compute_number_of_days()
        for holiday in self:
            if holiday.date_from and holiday.date_to:
                # Verificar si consecutive_days es True
                if holiday.holiday_status_id.consecutive_days:
                    delta = holiday.date_to - holiday.date_from
                    holiday.number_of_days = (
                        delta.days + 1
                    )  # +1 para incluir ambos días
                else:
                    pass
            else:
                pass

    VACATION_START_FIELDS = {
        "date_from",
        "date_to",
        "request_date_from",
        "holiday_status_id",
        "employee_id",
    }

    @api.model_create_multi
    def create(self, vals_list):
        is_manager = self.env.user.has_group("hr_holidays.group_hr_holidays_manager")
        should_check_mudanza_quota = not is_manager
        if not is_manager:
            for vals in vals_list:
                holiday_status_id = vals.get("holiday_status_id")
                if not holiday_status_id:
                    continue
                holiday_status = self.env["hr.leave.type"].browse(holiday_status_id)
                # Reglas personalizadas solo para vacaciones.
                if not self._is_vacation_leave_type(holiday_status):
                    continue
                self.check_date_range([vals])
        leaves = super(HrLeave, self).create(vals_list)
        leaves._check_vacation_start_date(check_weekday=not is_manager)
        leaves._check_mudanza_company_context()
        if should_check_mudanza_quota:
            leaves._check_mudanza_available_days()
        return leaves

    def write(self, vals):
        is_manager = self.env.user.has_group("hr_holidays.group_hr_holidays_manager")
        should_check_mudanza_quota = not is_manager
        result = super(HrLeave, self).write(vals)
        if self.VACATION_START_FIELDS.intersection(vals):
            self._check_vacation_start_date(check_weekday=not is_manager)
        self._check_mudanza_company_context()
        if should_check_mudanza_quota:
            self._check_mudanza_available_days()
        return result

    def action_approve(self):
        self._check_vacation_start_date(check_weekday=False)
        return super().action_approve()

    def action_validate(self):
        self._check_vacation_start_date(check_weekday=False)
        return super().action_validate()

    def _is_vacation_leave_type(self, holiday_status):
        name = (holiday_status.name or "").lower()
        return holiday_status.time_type == "other" and "vacacion" in name

    def _is_mudanza_leave(self):
        self.ensure_one()
        name = (self.holiday_status_id.name or "").lower()
        return self.holiday_status_id.requires_allocation == "no" and "mudanza" in name

    def _check_mudanza_company_context(self):
        allowed_company_ids = set(
            self.env.context.get("allowed_company_ids") or self.env.companies.ids
        )
        for leave in self:
            if (
                leave.holiday_type != "employee"
                or not leave.employee_id
                or not leave._is_mudanza_leave()
            ):
                continue

            employee_company = leave.employee_id._get_holidays_reference_company()
            if not employee_company:
                continue

            if not leave.employee_id._is_holidays_company_allowed(employee_company):
                raise ValidationError(
                    _(
                        "El empleado no pertenece a la empresa configurada para esta ausencia."
                    )
                )

            if employee_company.id not in allowed_company_ids:
                raise ValidationError(
                    _(
                        "No puede registrar días de mudanza fuera de la empresa del empleado."
                    )
                )

            if (
                leave.holiday_status_id.company_id
                and leave.holiday_status_id.company_id != employee_company
            ):
                raise ValidationError(
                    _(
                        "El tipo de ausencia de mudanza no pertenece a la empresa del empleado."
                    )
                )

    def _check_mudanza_available_days(self):
        for leave in self:
            if (
                leave.holiday_type != "employee"
                or not leave.employee_id
                or leave.state not in ["confirm", "validate1", "validate"]
                or not leave._is_mudanza_leave()
            ):
                continue

            employee_company = leave.employee_id._get_holidays_reference_company()
            if not employee_company:
                continue

            leave_date = leave.date_from.date() if leave.date_from else fields.Date.context_today(self)
            year_start = leave_date.replace(month=1, day=1)
            year_end = leave_date.replace(month=12, day=31)
            next_year_start = year_end + timedelta(days=1)

            consumed_days = self.env["hr.leave"].search(
                [
                    ("id", "!=", leave.id),
                    ("employee_id", "=", leave.employee_id.id),
                    ("employee_id.company_id", "=", employee_company.id),
                    ("holiday_status_id", "=", leave.holiday_status_id.id),
                    ("holiday_status_id.company_id", "in", [False, employee_company.id]),
                    ("state", "in", ["confirm", "validate1", "validate"]),
                    ("date_from", ">=", fields.Datetime.to_datetime(year_start)),
                    ("date_from", "<", fields.Datetime.to_datetime(next_year_start)),
                ]
            ).mapped("number_of_days")
            available_days = max(2.0 - sum(consumed_days), 0.0)
            if leave.number_of_days > available_days:
                raise ValidationError(
                    _(
                        "Solo dispone de %s día(s) de mudanza en el año."
                    )
                    % round(available_days, 2)
                )

    def _get_vacation_start_date(self):
        self.ensure_one()
        if self.request_date_from:
            return self.request_date_from
        if not self.date_from:
            return False
        tz = timezone(self.employee_id.tz or self.env.user.tz or "UTC")
        return utc.localize(self.date_from).astimezone(tz).date()

    def _get_next_vacation_working_day(self, day, holidays, working_weekdays):
        self.ensure_one()
        for _offset in range(MAX_HOLIDAY_LOOKUP_DAYS):
            if self.employee_id._is_vacation_working_day(day, holidays, working_weekdays):
                return day
            day += timedelta(days=1)
        return day

    def _is_vacation_start_weekday_allowed(self, start, assigned_weekday, holidays, working_weekdays):
        """The start must be the configured weekday, or the first working day
        after one or more consecutive holidays that begin on that weekday."""
        self.ensure_one()
        if start.weekday() == assigned_weekday:
            return True
        day = start - timedelta(days=1)
        for _offset in range(MAX_HOLIDAY_LOOKUP_DAYS):
            if day in holidays:
                if day.weekday() == assigned_weekday:
                    return True
            elif day.weekday() in working_weekdays:
                return False
            day -= timedelta(days=1)
        return False

    def _get_vacation_start_error(self, check_weekday):
        self.ensure_one()
        leave_type = self.holiday_status_id
        if (
            self.state in ("refuse", "cancel")
            or self.holiday_type != "employee"
            or not self.employee_id
            or not leave_type.assign_start_date
            or not self._is_vacation_leave_type(leave_type)
        ):
            return False
        start = self._get_vacation_start_date()
        if not start:
            return False

        employee = self.employee_id
        holidays = employee._get_vacation_holiday_dates(
            start - timedelta(days=MAX_HOLIDAY_LOOKUP_DAYS),
            start + timedelta(days=MAX_HOLIDAY_LOOKUP_DAYS),
        )
        working_weekdays = employee._get_vacation_working_weekdays()

        if start in holidays:
            next_day = self._get_next_vacation_working_day(start, holidays, working_weekdays)
            return _(
                "Las vacaciones no pueden comenzar en un feriado (%(holiday)s). "
                "Pueden comenzar el siguiente día hábil: %(next_day)s."
            ) % {
                "holiday": start.strftime("%d/%m/%Y"),
                "next_day": next_day.strftime("%d/%m/%Y"),
            }

        assigned_weekday = WEEKDAYS[leave_type.assign_start_date]
        if check_weekday and not self._is_vacation_start_weekday_allowed(
            start, assigned_weekday, holidays, working_weekdays
        ):
            day_label = dict(
                leave_type._fields["assign_start_date"]._description_selection(self.env)
            ).get(leave_type.assign_start_date, leave_type.assign_start_date)
            return _(
                "La fecha de inicio de las vacaciones debe ser %s, o el siguiente "
                "día hábil si ese día es feriado."
            ) % day_label.lower()
        return False

    def _check_vacation_start_date(self, check_weekday=True):
        for leave in self:
            error = leave._get_vacation_start_error(check_weekday)
            if error:
                raise ValidationError(error)

    def check_date_range(self, vals_list):
        for vals in vals_list:
            holiday_status_id = vals.get("holiday_status_id", False)
            holiday_status = self.env["hr.leave.type"].browse(holiday_status_id)
            date_from = vals.get("date_from", False)
            date_from_obj = datetime.strptime(date_from, "%Y-%m-%d %H:%M:%S").date()
            date_to = vals.get("date_to", False)
            date_to_obj = datetime.strptime(date_to, "%Y-%m-%d %H:%M:%S").date()
            employee_id = vals.get("employee_id", False)
            number_of_days = vals.get("number_of_days", False)

            correct_allocation = self.check_correct_allocation(
                holiday_status_id, employee_id
            )

            allocation = self.env["hr.leave.allocation"].search(
                [
                    ("holiday_status_id", "=", holiday_status_id),
                    ("employee_id", "=", employee_id),
                    ("state", "=", "validate"),
                ]
            )
            if not allocation:
                raise ValidationError(_("No validated assignments found"))
            dated_allocations = allocation.filtered(
                lambda alloc: alloc.date_from and alloc.date_to
            )
            if not dated_allocations or not (date_from_obj and date_to_obj):
                continue
            # Basta con que la solicitud entre en el período de una asignación.
            matching = dated_allocations.filtered(
                lambda alloc: alloc.date_from <= date_from_obj
                and date_to_obj <= alloc.date_to
            )
            if not matching:
                alloc = dated_allocations.sorted("date_from", reverse=True)[0]
                raise ValidationError(
                    _("El rango de fechas debe estar entre %s y %s.")
                    % (alloc.date_from, alloc.date_to)
                )
            alloc = matching.sorted("date_from", reverse=True)[0]
            # Verificar que la cantidad de dias pedidos no son mas que los asignados
            if number_of_days > alloc.number_of_days:
                raise ValidationError(
                    _("Superó los %s días que tiene disponibles.")
                    % int(alloc.number_of_days)
                )
            # Verificar si el número de días solicitados es un múltiplo de 7
            if alloc.number_of_days >= 14:
                if int(number_of_days) not in range(
                    7, int(alloc.number_of_days) + 1, 7
                ):
                    raise ValidationError(
                        "Los días solicitados deben ser en bloques de 7 días"
                    )
            elif number_of_days != alloc.number_of_days:
                raise ValidationError(
                    _("Debe tomar exactamente %s días.")
                    % int(alloc.number_of_days)
                )

    def check_correct_allocation(self, holiday_status_id, employee_id):
        all_allocation = self.env["hr.leave.allocation"].search(
            [("employee_id", "=", employee_id), ("state", "=", "validate")]
        )

        # Filtrar la asignación que tiene first_end en True
        correct_allocation = next(
            (
                alloc
                for alloc in all_allocation
                if alloc.holiday_status_id.first_end
                and alloc.holiday_status_id.virtual_remaining_leaves > 0
            ),
            None,
        )

        if (
            correct_allocation
            and correct_allocation.holiday_status_id.id != holiday_status_id
        ):
            raise ValidationError(
                f"Usted tiene {correct_allocation.holiday_status_id.name} antes que las seleccionadas."
            )

        else:
            pass
