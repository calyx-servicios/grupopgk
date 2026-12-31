# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

PLANNING_CONTEXT = "quoter_planning_workflow"
PLANNING_STATES = [
    ("pending", "Pendiente de validación"),
    ("validated", "Planificación validada"),
    ("rejected", "Rechazada"),
]
PLANNING_FIELDS = {
    "quoter_planning_state",
    "quoter_planning_validated_by",
    "quoter_planning_validated_date",
    "quoter_planning_rejected_by",
    "quoter_planning_rejected_date",
    "quoter_planning_reject_comment",
}


class ProjectTask(models.Model):
    """Validación de la planificación inicial de la Tarea Padre por el equipo."""

    _inherit = "project.task"

    quoter_planning_state = fields.Selection(
        selection=PLANNING_STATES,
        string="Planificación",
        readonly=True,
        copy=False,
        index=True,
        tracking=True,
        help="El equipo del servicio valida que las horas planificadas alcancen antes "
        "de empezar. Hasta entonces no se cargan horas en el servicio.",
    )
    quoter_planning_validated_by = fields.Many2one(
        comodel_name="res.users", string="Validada por", readonly=True, copy=False
    )
    quoter_planning_validated_date = fields.Datetime(
        string="Fecha de validación", readonly=True, copy=False
    )
    quoter_planning_rejected_by = fields.Many2one(
        comodel_name="res.users", string="Rechazada por", readonly=True, copy=False
    )
    quoter_planning_rejected_date = fields.Datetime(
        string="Fecha del rechazo", readonly=True, copy=False
    )
    quoter_planning_reject_comment = fields.Text(
        string="Motivo del rechazo", readonly=True, copy=False
    )
    quoter_planning_can_validate = fields.Boolean(
        compute="_compute_quoter_planning_can_validate"
    )
    quoter_service_planning_state = fields.Selection(
        selection=PLANNING_STATES,
        string="Planificación del servicio",
        compute="_compute_quoter_service_planning_state",
        help="Estado de la planificación de la Tarea Padre de la que cuelga la tarea.",
    )

    @api.depends("quoter_planning_state", "child_ids.user_ids")
    @api.depends_context("uid")
    def _compute_quoter_planning_can_validate(self):
        for task in self:
            task.quoter_planning_can_validate = bool(
                task.quoter_is_service_parent
                and task.quoter_planning_state == "pending"
                and self.env.user in task._quoter_planning_team()
            )

    @api.depends("parent_id", "quoter_planning_state")
    def _compute_quoter_service_planning_state(self):
        for task in self:
            parent = task if task.quoter_is_service_parent else task._quoter_service_parent()
            task.quoter_service_planning_state = parent.quoter_planning_state

    def _quoter_planning_team(self):
        """Colaboradores asignados a las subtareas del servicio (todos los niveles),
        sin las tareas fijas de Gerente y Socio."""
        self.ensure_one()
        # Se recorre child_ids en lugar de buscar por id: el formulario recalcula el
        # equipo sobre el registro en edición, que todavía no tiene id en la base.
        users = self.env["res.users"]
        children = self.sudo().child_ids
        while children:
            users |= children.filtered(lambda t: not t.quoter_fixed_role).mapped("user_ids")
            children = children.child_ids
        return users

    # ------------------------------------------------------------------
    # Protección de los campos del circuito
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        if not (
            self.env.context.get(PLANNING_CONTEXT) or self._quoter_is_generation()
        ):
            for vals in vals_list:
                if PLANNING_FIELDS.intersection(vals):
                    raise UserError(
                        _("La validación de la planificación se registra con sus botones.")
                    )
        return super().create(vals_list)

    def write(self, vals):
        if PLANNING_FIELDS.intersection(vals) and not (
            self.env.context.get(PLANNING_CONTEXT) or self._quoter_is_generation()
        ):
            raise UserError(
                _("La validación de la planificación se registra con sus botones.")
            )
        return super().write(vals)

    def _quoter_planning_write(self, vals):
        return self.sudo().with_context(**{PLANNING_CONTEXT: True}).write(vals)

    # ------------------------------------------------------------------
    # Circuito
    # ------------------------------------------------------------------

    def _quoter_planning_check_team(self):
        self.ensure_one()
        if not self.quoter_is_service_parent:
            raise UserError(_("La planificación se valida en la Tarea Padre del servicio."))
        if self.quoter_planning_state != "pending":
            raise UserError(
                _("La planificación de «%s» no está pendiente de validación.") % self.name
            )
        team = self._quoter_planning_team()
        if not team:
            raise UserError(
                _(
                    "«%s» todavía no tiene colaboradores asignados en sus subtareas: "
                    "el PM debe planificar el servicio antes de validarlo."
                )
                % self.name
            )
        if self.env.user not in team:
            raise AccessError(
                _(
                    "Solo los colaboradores asignados a las subtareas de «%s» validan "
                    "o rechazan su planificación."
                )
                % self.name
            )

    def _quoter_planning_close_activities(self):
        summary = _("Ajustar planificación")
        self.sudo().activity_ids.filtered(lambda a: a.summary == summary).action_feedback(
            feedback=_("Planificación reenviada o validada.")
        )

    def action_quoter_planning_validate(self):
        for task in self:
            task._quoter_planning_check_team()
            task._quoter_planning_write(
                {
                    "quoter_planning_state": "validated",
                    "quoter_planning_validated_by": self.env.user.id,
                    "quoter_planning_validated_date": fields.Datetime.now(),
                }
            )
            task._quoter_planning_close_activities()
            task.sudo().message_post(
                body=_(
                    "Planificación validada por %s: el equipo ya puede cargar horas en "
                    "el servicio."
                )
                % self.env.user.name
            )
        return True

    def action_quoter_planning_open_reject(self):
        self.ensure_one()
        self._quoter_planning_check_team()
        return {
            "type": "ir.actions.act_window",
            "name": _("Rechazar planificación"),
            "res_model": "quoter.planning.reject.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_task_id": self.id},
        }

    def _quoter_planning_reject(self, comment):
        self.ensure_one()
        self._quoter_planning_check_team()
        comment = (comment or "").strip()
        if not comment:
            raise UserError(_("Indique por qué las horas planificadas no alcanzan."))
        self._quoter_planning_write(
            {
                "quoter_planning_state": "rejected",
                "quoter_planning_rejected_by": self.env.user.id,
                "quoter_planning_rejected_date": fields.Datetime.now(),
                "quoter_planning_reject_comment": comment,
            }
        )
        pm = self._quoter_project_pms(self.project_id)[:1]
        task = self.sudo()
        if pm:
            task.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=pm.id,
                summary=_("Ajustar planificación"),
                note=_("%(user)s rechazó la planificación: %(comment)s")
                % {"user": self.env.user.name, "comment": comment},
            )
        task.message_post(
            body=_("Planificación rechazada por %(user)s: %(comment)s")
            % {"user": self.env.user.name, "comment": comment}
        )
        return True

    def action_quoter_planning_resubmit(self):
        for task in self:
            if task.quoter_planning_state != "rejected":
                raise UserError(_("La planificación de «%s» no está rechazada.") % task.name)
            if not self._quoter_user_is_pm(task.project_id):
                raise AccessError(
                    _("Solo el PM del proyecto reenvía la planificación a validación.")
                )
            task._quoter_planning_write({"quoter_planning_state": "pending"})
            task._quoter_planning_close_activities()
            team = task._quoter_planning_team()
            task.sudo().message_post(
                body=_(
                    "%s ajustó la planificación y la reenvió a validación del equipo."
                )
                % self.env.user.name,
                partner_ids=team.mapped("partner_id").ids,
            )
        return True
