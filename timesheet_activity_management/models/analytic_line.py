import json

from lxml import etree

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class AccountAnalyticLine(models.Model):
    _inherit = "account.analytic.line"

    hour_type_id = fields.Many2one(
        "timesheet.hour.type",
        string="Tipo de hora",
        ondelete="restrict",
        index=True,
        copy=True,
    )
    activity_date = fields.Date(
        string="Fecha de actividad",
        index=True,
        copy=True,
    )
    hour_type_in_management_report = fields.Boolean(
        related="hour_type_id.include_in_management_report",
        string="Tipo incluido en reporte de gestión",
    )
    hour_classification_required = fields.Boolean(
        string="Exige tipo de hora y fecha de actividad",
        compute="_compute_hour_classification_required",
        compute_sudo=True,
        # Un formulario nuevo no calcula el campo hasta que cambia algún dato.
        default=lambda self: self._user_requires_hour_classification(
            self.env.user, self._default_classification_project()
        ),
    )

    @api.model
    def _classification_required_for(self, company, project):
        """Regla única: la compañía lo exige y el proyecto no es RPA."""
        return bool(
            project
            and company.sudo().require_hour_classification
            and not project.sudo().is_rpa_project
        )

    @api.model
    def _user_requires_hour_classification(self, user, project):
        """Según la compañía del empleado del usuario; si no tiene, la activa."""
        company = user.sudo().employee_ids[:1].company_id or self.env.company
        return self._classification_required_for(company, project)

    @api.model
    def _default_classification_project(self):
        return self.env["project.project"].browse(
            self.env.context.get("default_project_id") or []
        )

    # Sin depender de los campos del empleado, la compañía o el proyecto: al
    # modificarlos Odoo buscaría todas sus líneas históricas para invalidar el
    # cálculo.
    @api.depends("employee_id", "user_id", "project_id")
    @api.depends_context("company")
    def _compute_hour_classification_required(self):
        # Manda la compañía del empleado: company_id sale de la cuenta
        # analítica del proyecto y no identifica a quien carga las horas.
        for line in self:
            if line.employee_id:
                required = self._classification_required_for(
                    line.employee_id.company_id, line.project_id)
            else:
                required = self._user_requires_hour_classification(
                    line.user_id, line.project_id)
            line.hour_classification_required = required

    def _show_hour_classification(self, project):
        """Indica si el usuario actual ve la clasificación en estas líneas.

        Quien solo carga sus horas depende de su propia compañía y del
        proyecto. Un aprobador también la ve si alguna línea la exige, para
        poder completarla.
        """
        if self._user_requires_hour_classification(self.env.user, project):
            return True
        return self.env.user.has_group(
            "hr_timesheet.group_hr_timesheet_approver"
        ) and any(self.mapped("hour_classification_required"))

    def _is_real_hour_entry(self):
        self.ensure_one()
        if (
            not self.project_id
            or not self.unit_amount
            or self.move_id
        ):
            return False
        if "consolidation_line" in self._fields and self.consolidation_line:
            return False
        allocation_project = self.env.ref(
            "timesheet_odoo.hours_to_allocate",
            raise_if_not_found=False,
        )
        return not allocation_project or self.project_id != allocation_project

    def _check_hour_entry_classification(self):
        """Exige la clasificación en las horas nuevas.

        Se llama solo desde create: las horas ya cargadas se pueden editar o
        mover de proyecto sin completarla.
        """
        for line in self:
            if (
                not line.hour_classification_required
                or not line._is_real_hour_entry()
            ):
                continue
            if not line.hour_type_id:
                raise ValidationError(_(
                    "Toda carga de horas debe indicar un tipo de hora."
                ))
            if not line.activity_date:
                raise ValidationError(_(
                    "Toda carga de horas debe indicar la fecha de actividad."
                ))
            if (
                line.hour_type_id.include_in_management_report
                and not (line.name or "").strip().strip("/")
            ):
                raise ValidationError(_(
                    "La descripción es obligatoria para los tipos incluidos "
                    "en el reporte de gestión."
                ))
            if line.timesheet_id and (
                line.activity_date < line.timesheet_id.start_of_period
                or line.activity_date > line.timesheet_id.end_of_period
            ):
                raise ValidationError(_(
                    "La fecha de actividad debe estar dentro del período "
                    "SIGE de la carga."
                ))

    @api.model
    def fields_view_get(self, view_id=None, view_type="form", toolbar=False,
                        submenu=False):
        """Oculta la clasificación en la lista según la compañía activa."""
        result = super().fields_view_get(
            view_id=view_id,
            view_type=view_type,
            toolbar=toolbar,
            submenu=submenu,
        )
        if (
            view_type == "tree"
            and not self.env.company.sudo().require_hour_classification
        ):
            doc = etree.XML(result["arch"])
            for node in doc.xpath(
                "//field[@name='activity_date' or @name='hour_type_id']"
            ):
                modifiers = json.loads(node.get("modifiers") or "{}")
                modifiers["column_invisible"] = True
                node.set("modifiers", json.dumps(modifiers))
            result["arch"] = etree.tostring(doc, encoding="unicode")
        return result

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            type_id = vals.get("hour_type_id")
            if type_id and not self.env["timesheet.hour.type"].browse(
                type_id
            ).active:
                raise ValidationError(_(
                    "No se puede asignar un tipo de hora archivado a una "
                    "carga nueva."
                ))
        lines = super().create(vals_list)
        lines._check_hour_entry_classification()
        return lines

    def write(self, vals):
        type_id = vals.get("hour_type_id")
        if type_id and any(line.hour_type_id.id != type_id for line in self):
            if not self.env["timesheet.hour.type"].browse(type_id).active:
                raise ValidationError(_(
                    "No se puede asignar un tipo de hora archivado a una "
                    "carga."
                ))
        return super().write(dict(vals))
