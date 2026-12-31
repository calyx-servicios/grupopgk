# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.float_utils import float_compare

from .project_task import _format_hours

COMMERCIAL_GROUP = "project_hours_request.group_project_hours_request_contratos"

ADJUSTMENT_REASONS = [
    ("client", "Imputable al cliente"),
    ("pgk", "Imputable a PGK"),
]


class ProjectTaskHoursRequest(models.Model):
    _inherit = "project.task.hours.request"

    quoter_adjustment_reason = fields.Selection(
        selection=ADJUSTMENT_REASONS,
        string="Motivo del ajuste",
        tracking=True,
        copy=False,
        help="Clasificación del ajuste que carga el PM al aprobar: si se debe al "
        "cliente o a ineficiencias internas.",
    )
    quoter_pm_id = fields.Many2one(
        comodel_name="res.users",
        string="PM",
        related="project_id.user_id",
        store=True,
    )
    quoter_can_classify = fields.Boolean(compute="_compute_quoter_can_classify")
    state = fields.Selection(
        selection_add=[("commercial", "Aprobación comercial"), ("approved",)],
        ondelete={"commercial": "set default"},
    )
    quoter_parent_task_id = fields.Many2one(
        comodel_name="project.task",
        string="Tarea Padre",
        readonly=True,
        index=True,
        copy=False,
    )
    quoter_approved_hours = fields.Float(
        string="Horas aprobadas",
        readonly=True,
        copy=False,
        help="Horas que se sumaron a la tarea. En los ajustes imputables al cliente "
        "las define el aprobador comercial y pueden ser menos que las pedidas.",
    )
    quoter_pm_approved_by = fields.Many2one(
        comodel_name="res.users", string="Aprobado por el PM", readonly=True, copy=False
    )
    quoter_pm_approval_date = fields.Datetime(
        string="Fecha de aprobación del PM", readonly=True, copy=False
    )
    quoter_commercial_approved_by = fields.Many2one(
        comodel_name="res.users",
        string="Aprobación comercial de",
        readonly=True,
        copy=False,
    )
    quoter_commercial_approval_date = fields.Datetime(
        string="Fecha de aprobación comercial", readonly=True, copy=False
    )

    def _quoter_is_request_pm(self):
        self.ensure_one()
        return self.task_id._quoter_user_is_pm(self.project_id)

    @api.depends_context("uid")
    def _compute_quoter_can_classify(self):
        for rec in self:
            rec.quoter_can_classify = bool(
                rec.quoter_task_request
                and rec.state == "pending"
                and rec._quoter_is_request_pm()
            )

    @api.depends_context("uid")
    def _compute_can_approve(self):
        """Las solicitudes de las tareas de un servicio las resuelve primero el PM,
        que clasifica el motivo del ajuste. Las imputables al cliente pasan después
        a la aprobación comercial (perfil Contratos)."""
        super()._compute_can_approve()
        is_commercial = self.env.user.has_group(COMMERCIAL_GROUP)
        for rec in self.filtered("quoter_task_request"):
            if rec.state == "pending":
                rec.can_approve = rec._quoter_is_request_pm()
            elif rec.state == "commercial":
                rec.can_approve = is_commercial or self.env.user.has_group(
                    "base.group_system"
                )
            else:
                rec.can_approve = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("quoter_adjustment_reason") and not self.env.su:
                task = self.env["project.task"].browse(vals.get("task_id"))
                if not task._quoter_user_is_pm(task.project_id):
                    raise AccessError(
                        _("El motivo del ajuste lo carga el PM del proyecto al aprobar.")
                    )
        records = super().create(vals_list)
        for rec in records.filtered("quoter_task_request"):
            # El PM resuelve la solicitud: se le avisa.
            if rec.quoter_pm_id.partner_id:
                rec.message_subscribe(partner_ids=rec.quoter_pm_id.partner_id.ids)
        return records

    def write(self, vals):
        if "quoter_adjustment_reason" not in vals or self.env.context.get(
            "hours_request_workflow"
        ):
            return super().write(vals)
        for rec in self:
            if not rec.quoter_task_request:
                raise UserError(
                    _("El motivo del ajuste aplica solo a las tareas de un servicio.")
                )
            if rec.state != "pending":
                raise UserError(
                    _(
                        "La solicitud ya no está Pendiente: el motivo del ajuste no "
                        "se cambia."
                    )
                )
            if not self.env.su and not rec._quoter_is_request_pm():
                raise AccessError(
                    _("Solo el PM del proyecto puede cargar el motivo del ajuste.")
                )
        others = dict(vals)
        reason = others.pop("quoter_adjustment_reason")
        if others:
            super().write(others)
        return super(
            ProjectTaskHoursRequest, self.with_context(hours_request_workflow=True)
        ).write({"quoter_adjustment_reason": reason})

    def _quoter_check_adjustment_reason(self):
        for rec in self:
            if not rec.quoter_adjustment_reason:
                raise UserError(
                    _(
                        "Antes de aprobar, cargue el Motivo del ajuste: «Imputable al "
                        "cliente» o «Imputable a PGK»."
                    )
                )

    # ------------------------------------------------------------------
    # Aprobación
    # ------------------------------------------------------------------

    def action_approve(self):
        quoter_requests = self.filtered("quoter_task_request")
        result = True
        if self - quoter_requests:
            result = super(ProjectTaskHoursRequest, self - quoter_requests).action_approve()
        for rec in quoter_requests:
            if rec.state == "commercial":
                # El aprobador comercial define cuántas horas aprueba.
                return rec._quoter_open_commercial_approval()
            rec._quoter_pm_approve()
        return result

    def _quoter_lock_pending(self, states):
        self.ensure_one()
        self.env.cr.execute(
            "SELECT id FROM project_task WHERE id = %s FOR UPDATE", [self.task_id.id]
        )
        self.invalidate_cache()
        if self.state not in states:
            raise UserError(_("La solicitud ya fue resuelta."))

    def _quoter_reason_label(self):
        return dict(ADJUSTMENT_REASONS)[self.quoter_adjustment_reason]

    def _quoter_pm_approve(self):
        """Aprobación del PM. Imputable a PGK: se suman las horas a la tarea, dentro
        de lo que la Tarea Padre tiene sin planificar. Imputable al cliente: pasa a
        la aprobación comercial sin tocar las horas."""
        self.ensure_one()
        if not self.can_approve:
            raise UserError(_("Solo el PM del proyecto puede aprobar esta solicitud."))
        self._quoter_check_adjustment_reason()
        self._quoter_lock_pending({"pending"})
        now = fields.Datetime.now()
        pm_vals = {
            "quoter_pm_approved_by": self.env.user.id,
            "quoter_pm_approval_date": now,
        }
        if self.quoter_adjustment_reason == "client":
            self.with_context(hours_request_workflow=True).write(
                dict(pm_vals, state="commercial")
            )
            self._quoter_notify_commercial()
            return
        parent = self.task_id.sudo()._quoter_service_parent()
        if float_compare(
            self.requested_hours, parent.quoter_available_hours, precision_digits=2
        ) > 0:
            raise UserError(
                _(
                    "La Tarea Padre «%(parent)s» tiene %(free)s h sin planificar y se "
                    "piden %(hours)s h. Un ajuste imputable a PGK se cubre con las "
                    "horas del servicio; si el ajuste lo pidió el cliente, clasifíquelo "
                    "como «Imputable al cliente» para que pase a aprobación comercial."
                )
                % {
                    "parent": parent.name,
                    "free": _format_hours(max(parent.quoter_available_hours, 0.0)),
                    "hours": _format_hours(self.requested_hours),
                }
            )
        self._quoter_grant_hours(self.requested_hours, pm_vals)

    def _quoter_notify_commercial(self):
        commercial = self.env.ref(COMMERCIAL_GROUP).users.filtered("active")
        if commercial:
            self.message_subscribe(partner_ids=commercial.mapped("partner_id").ids)
        self.message_post(
            body=_(
                "Aprobada por el PM (%(reason)s): pasa a aprobación comercial por "
                "%(hours)s h. Las horas de la tarea no cambian hasta esa aprobación."
            )
            % {
                "reason": self._quoter_reason_label(),
                "hours": _format_hours(self.requested_hours),
            },
            subtype_xmlid="mail.mt_comment",
            partner_ids=commercial.mapped("partner_id").ids,
        )

    def _quoter_open_commercial_approval(self):
        self.ensure_one()
        if not self.can_approve:
            raise UserError(
                _("La aprobación comercial la da el perfil Contratos.")
            )
        return {
            "type": "ir.actions.act_window",
            "name": _("Aprobación comercial"),
            "res_model": "quoter.hours.request.commercial.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_request_id": self.id,
                "default_approved_hours": self.requested_hours,
            },
        }

    def _quoter_commercial_approve(self, hours):
        """Aprobación comercial de un ajuste imputable al cliente: puede aprobar menos
        horas que las pedidas. Las horas se suman a lo vendido del servicio y a la
        tarea."""
        self.ensure_one()
        if self.state != "commercial" or not self.can_approve:
            raise UserError(_("La aprobación comercial la da el perfil Contratos."))
        if float_compare(hours, 0.0, precision_digits=2) <= 0:
            raise UserError(_("Las horas aprobadas deben ser mayores a cero."))
        if float_compare(hours, self.requested_hours, precision_digits=2) > 0:
            raise UserError(
                _(
                    "No se pueden aprobar más horas que las pedidas (%s h)."
                )
                % _format_hours(self.requested_hours)
            )
        self._quoter_lock_pending({"commercial"})
        self._quoter_grant_hours(
            hours,
            {
                "quoter_commercial_approved_by": self.env.user.id,
                "quoter_commercial_approval_date": fields.Datetime.now(),
            },
        )

    def _quoter_grant_hours(self, hours, extra_vals):
        """Cierra la solicitud como aprobada y suma las horas a la tarea."""
        now = fields.Datetime.now()
        self.with_context(hours_request_workflow=True).write(
            dict(
                extra_vals,
                state="approved",
                approved_by=self.env.user.id,
                approval_date=now,
                quoter_approved_hours=hours,
            )
        )
        # Con el ajuste aprobado, la Tarea Padre ya cuenta las horas del cliente.
        task = self.task_id.sudo()
        task.write({"planned_hours": task.planned_hours + hours})
        partial = float_compare(hours, self.requested_hours, precision_digits=2) < 0
        body = _(
            "Solicitud aprobada (%(reason)s): %(hours)s h%(partial)s. Horas "
            "planificadas de «%(task)s»: %(planned)s h."
        ) % {
            "reason": self._quoter_reason_label(),
            "hours": _format_hours(hours),
            "partial": partial
            and _(" de %s h pedidas") % _format_hours(self.requested_hours)
            or "",
            "task": task.name,
            "planned": _format_hours(task.planned_hours),
        }
        self.message_post(body=body, subtype_xmlid="mail.mt_comment")
        task.message_post(body=body)
