# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.float_utils import float_compare

from .project_task import _format_hours

ADHOC_CONTEXT = "quoter_adhoc_workflow"
ADHOC_STATES = [
    ("pending", "Pendiente de aprobación"),
    ("approved", "Aprobada"),
    ("rejected", "Rechazada"),
]
ADHOC_WORKFLOW_FIELDS = {
    "quoter_is_adhoc",
    "quoter_adhoc_state",
    "quoter_adhoc_requested_by",
    "quoter_adhoc_approved_by",
    "quoter_adhoc_approval_date",
    "quoter_adhoc_extra_hours",
    "quoter_adhoc_stock_at_request",
}


class ProjectProject(models.Model):
    _inherit = "project.project"

    quoter_stock_cap = fields.Float(
        string="Stock de horas del proyecto",
        compute="_compute_quoter_stock",
        help="Horas vendidas de los servicios, más las adicionales aprobadas al cliente "
        "y las autorizadas por encima del stock para tareas Ad Hoc.",
    )
    quoter_stock_planned = fields.Float(
        string="Horas comprometidas",
        compute="_compute_quoter_stock",
        help="Horas planificadas en las subtareas de los servicios y en las tareas Ad "
        "Hoc aprobadas.",
    )
    quoter_adhoc_hours = fields.Float(
        string="Horas en tareas Ad Hoc",
        compute="_compute_quoter_stock",
    )
    quoter_stock_available = fields.Float(
        string="Stock de horas disponible",
        compute="_compute_quoter_stock",
    )
    quoter_is_project_pm = fields.Boolean(compute="_compute_quoter_project_pm")

    @api.depends_context("uid")
    def _compute_quoter_project_pm(self):
        Task = self.env["project.task"]
        for project in self:
            project.quoter_is_project_pm = bool(
                project.quoter_area_block_id and Task._quoter_user_is_pm(project)
            )

    def _quoter_stock(self, exclude=None):
        """Stock de horas del proyecto: lo vendido en sus servicios (con los ajustes
        aprobados) contra lo planificado en sus subtareas y en las tareas Ad Hoc
        aprobadas."""
        self.ensure_one()
        Task = self.env["project.task"].sudo().with_context(active_test=True)
        parents = Task.search(
            [("project_id", "=", self.id), ("quoter_is_service_parent", "=", True)]
        )
        adhoc = Task.search(
            [
                ("project_id", "=", self.id),
                ("quoter_is_adhoc", "=", True),
                ("quoter_adhoc_state", "=", "approved"),
            ]
        )
        if exclude:
            adhoc -= exclude
        adhoc_hours = sum(adhoc.mapped("planned_hours"))
        cap = sum(parents.mapped("quoter_hours_cap")) + sum(
            adhoc.mapped("quoter_adhoc_extra_hours")
        )
        planned = sum(parents.mapped("subtask_planned_hours")) + adhoc_hours
        return {
            "cap": cap,
            "planned": planned,
            "adhoc": adhoc_hours,
            "available": cap - planned,
            "has_services": bool(parents),
        }

    def _compute_quoter_stock(self):
        for project in self:
            if not isinstance(project.id, int) or not project.quoter_area_block_id:
                project.update(
                    {
                        "quoter_stock_cap": 0.0,
                        "quoter_stock_planned": 0.0,
                        "quoter_adhoc_hours": 0.0,
                        "quoter_stock_available": 0.0,
                    }
                )
                continue
            stock = project._quoter_stock()
            project.update(
                {
                    "quoter_stock_cap": stock["cap"],
                    "quoter_stock_planned": stock["planned"],
                    "quoter_adhoc_hours": stock["adhoc"],
                    "quoter_stock_available": stock["available"],
                }
            )

    def action_quoter_new_adhoc_task(self):
        self.ensure_one()
        if not self.quoter_is_project_pm:
            raise AccessError(_("Solo el PM del proyecto puede crear tareas Ad Hoc."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Nueva tarea Ad Hoc"),
            "res_model": "quoter.adhoc.task.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_project_id": self.id},
        }

    def action_quoter_view_adhoc_tasks(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "quoter_project.action_quoter_adhoc_tasks"
        )
        action["domain"] = [("quoter_is_adhoc", "=", True), ("project_id", "=", self.id)]
        action["context"] = {"default_project_id": self.id}
        return action


class ProjectTask(models.Model):
    _inherit = "project.task"

    quoter_is_adhoc = fields.Boolean(
        string="Ad Hoc",
        readonly=True,
        copy=False,
        index=True,
        help="Tarea no cotizada que pidió el cliente; consume el stock de horas del "
        "proyecto.",
    )
    quoter_adhoc_state = fields.Selection(
        selection=ADHOC_STATES,
        string="Estado Ad Hoc",
        readonly=True,
        copy=False,
        index=True,
        tracking=True,
    )
    quoter_execution_date = fields.Date(
        string="Fecha de ejecución", copy=False, tracking=True
    )
    quoter_adhoc_requested_by = fields.Many2one(
        comodel_name="res.users", string="Pedida por", readonly=True, copy=False
    )
    quoter_adhoc_stock_at_request = fields.Float(
        string="Stock disponible al crearla",
        readonly=True,
        copy=False,
    )
    quoter_adhoc_approved_by = fields.Many2one(
        comodel_name="res.users", string="Resuelta por", readonly=True, copy=False
    )
    quoter_adhoc_approval_date = fields.Datetime(
        string="Fecha de resolución", readonly=True, copy=False
    )
    quoter_adhoc_extra_hours = fields.Float(
        string="Horas autorizadas sobre el stock",
        readonly=True,
        copy=False,
        help="Horas que la tarea usa por encima del stock del proyecto, autorizadas "
        "por el Socio al aprobarla.",
    )
    quoter_adhoc_can_approve = fields.Boolean(compute="_compute_quoter_adhoc_can_approve")

    # ------------------------------------------------------------------
    # Aprobadores
    # ------------------------------------------------------------------

    @api.model
    def _quoter_adhoc_approvers(self, project):
        """Socio de la propuesta que originó el proyecto; si no tiene, los usuarios con
        perfil Quoter - Socio."""
        order = project.sudo().quoter_area_block_id.order_id
        if order.quoter_partner_id:
            return order.quoter_partner_id
        return self.env.ref("quoter.group_quoter_partner").sudo().users.filtered("active")

    @api.depends_context("uid")
    def _compute_quoter_adhoc_can_approve(self):
        is_admin = self.env.user.has_group("base.group_system")
        for task in self:
            task.quoter_adhoc_can_approve = bool(
                task.quoter_is_adhoc
                and task.quoter_adhoc_state == "pending"
                and (is_admin or self.env.user in self._quoter_adhoc_approvers(task.project_id))
            )

    # ------------------------------------------------------------------
    # Protección
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get(ADHOC_CONTEXT) and any(
            ADHOC_WORKFLOW_FIELDS.intersection(vals) for vals in vals_list
        ):
            raise UserError(
                _("Las tareas Ad Hoc se crean con el botón «Nueva tarea Ad Hoc» del proyecto.")
            )
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.context.get(ADHOC_CONTEXT):
            if ADHOC_WORKFLOW_FIELDS.intersection(vals):
                raise UserError(
                    _("El estado de una tarea Ad Hoc solo cambia con su aprobación.")
                )
            adhoc = self.filtered("quoter_is_adhoc")
            if adhoc and "project_id" in vals:
                raise UserError(
                    _("Una tarea Ad Hoc queda siempre en el proyecto en el que se creó.")
                )
            unresolved = adhoc.filtered(lambda t: t.quoter_adhoc_state != "approved")
            if unresolved and "planned_hours" in vals:
                raise UserError(
                    _(
                        "La tarea Ad Hoc «%s» no está aprobada: sus horas no se cambian."
                    )
                    % unresolved[0].name
                )
        return super().write(vals)

    @api.constrains("quoter_is_adhoc", "project_id", "planned_hours", "quoter_execution_date")
    def _check_quoter_adhoc_data(self):
        for task in self.filtered("quoter_is_adhoc"):
            if not task.project_id:
                raise ValidationError(
                    _("Una tarea Ad Hoc tiene que estar vinculada a un proyecto.")
                )
            if float_compare(task.planned_hours, 0.0, precision_digits=2) <= 0:
                raise ValidationError(
                    _("La tarea Ad Hoc «%s» necesita una estimación de horas.") % task.name
                )
            if not task.quoter_execution_date:
                raise ValidationError(
                    _("La tarea Ad Hoc «%s» necesita una fecha de ejecución.") % task.name
                )

    @api.constrains("planned_hours", "parent_id", "active", "project_id", "quoter_adhoc_state")
    def _check_quoter_project_stock(self):
        """Lo planificado en las subtareas de los servicios y en las tareas Ad Hoc
        aprobadas no puede superar el stock de horas del proyecto."""
        # Primero el control por servicio, que da el mensaje más preciso.
        self._check_quoter_sold_hours_cap()
        projects = self.env["project.project"]
        for task in self:
            if task.quoter_is_adhoc or task.sudo()._quoter_service_parent():
                projects |= task.project_id
        for project in projects:
            stock = project._quoter_stock()
            if float_compare(stock["available"], 0.0, precision_digits=2) < 0:
                raise ValidationError(
                    _(
                        "El proyecto «%(project)s» tiene %(cap)s h de stock y quedarían "
                        "%(planned)s h comprometidas (%(adhoc)s h en tareas Ad Hoc). "
                        "Reduzca la planificación o cree una tarea Ad Hoc para que la "
                        "apruebe el Socio."
                    )
                    % {
                        "project": project.name,
                        "cap": _format_hours(stock["cap"]),
                        "planned": _format_hours(stock["planned"]),
                        "adhoc": _format_hours(stock["adhoc"]),
                    }
                )

    # ------------------------------------------------------------------
    # Alta y aprobación
    # ------------------------------------------------------------------

    @api.model
    def _quoter_create_adhoc(self, project, vals):
        """Crea la tarea Ad Hoc: con stock suficiente queda aprobada; si no, queda
        pendiente de la aprobación del Socio."""
        if not project:
            raise UserError(_("Una tarea Ad Hoc tiene que estar vinculada a un proyecto."))
        if not self._quoter_user_is_pm(project):
            raise AccessError(_("Solo el PM del proyecto puede crear tareas Ad Hoc."))
        stock = project._quoter_stock()
        if not stock["has_services"]:
            raise UserError(
                _(
                    "El proyecto «%s» no tiene servicios vendidos: no hay stock de horas "
                    "contra el cual validar la tarea Ad Hoc."
                )
                % project.name
            )
        hours = vals.get("planned_hours") or 0.0
        enough = float_compare(hours, stock["available"], precision_digits=2) <= 0
        task = (
            self.sudo()
            .with_context(**{ADHOC_CONTEXT: True, "mail_create_nolog": True})
            .create(
                dict(
                    vals,
                    project_id=project.id,
                    parent_id=False,
                    sale_line_id=False,
                    quoter_is_adhoc=True,
                    quoter_adhoc_state="approved" if enough else "pending",
                    quoter_adhoc_requested_by=self.env.user.id,
                    quoter_adhoc_stock_at_request=stock["available"],
                )
            )
        )
        params = {
            "user": self.env.user.name,
            "hours": _format_hours(hours),
            "stock": _format_hours(max(stock["available"], 0.0)),
        }
        if enough:
            task.message_post(
                body=_(
                    "Tarea Ad Hoc creada por %(user)s: %(hours)s h. Había %(stock)s h "
                    "de stock disponible en el proyecto; se descuentan sin aprobación."
                )
                % params
            )
        else:
            approvers = self._quoter_adhoc_approvers(project)
            task.message_subscribe(partner_ids=approvers.mapped("partner_id").ids)
            task.message_post(
                body=_(
                    "Tarea Ad Hoc creada por %(user)s: %(hours)s h, pero el proyecto tiene "
                    "%(stock)s h de stock disponible. Queda pendiente de aprobación del "
                    "Socio y no admite carga de horas hasta aprobarse."
                )
                % params,
                subtype_xmlid="mail.mt_comment",
                partner_ids=approvers.mapped("partner_id").ids,
            )
            for approver in approvers:
                task.activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=approver.id,
                    summary=_("Aprobar tarea Ad Hoc"),
                    note=_("La tarea supera el stock de horas del proyecto."),
                )
        return task.with_env(self.env)

    def _quoter_adhoc_check_can_resolve(self):
        self.ensure_one()
        if not self.quoter_is_adhoc or self.quoter_adhoc_state != "pending":
            raise UserError(_("La tarea no está pendiente de aprobación."))
        if not self.quoter_adhoc_can_approve:
            raise AccessError(
                _("La tarea Ad Hoc la aprueba el Socio de la propuesta del proyecto.")
            )

    def _quoter_adhoc_close_activities(self, feedback):
        activities = self.sudo().activity_ids.filtered(
            lambda a: a.summary == _("Aprobar tarea Ad Hoc")
        )
        activities.action_feedback(feedback=feedback)

    def action_quoter_adhoc_approve(self):
        for task in self:
            task._quoter_adhoc_check_can_resolve()
            stock = task.project_id._quoter_stock()
            extra = max(task.planned_hours - stock["available"], 0.0)
            task.sudo().with_context(**{ADHOC_CONTEXT: True}).write(
                {
                    "quoter_adhoc_state": "approved",
                    "quoter_adhoc_extra_hours": extra,
                    "quoter_adhoc_approved_by": self.env.user.id,
                    "quoter_adhoc_approval_date": fields.Datetime.now(),
                }
            )
            body = _(
                "Tarea Ad Hoc aprobada por %(user)s: %(hours)s h, %(extra)s h por encima "
                "del stock del proyecto. Ya admite carga de horas."
            ) % {
                "user": self.env.user.name,
                "hours": _format_hours(task.planned_hours),
                "extra": _format_hours(extra),
            }
            task._quoter_adhoc_close_activities(body)
            task.message_post(body=body, subtype_xmlid="mail.mt_comment")
        return True

    def action_quoter_adhoc_reject(self):
        for task in self:
            task._quoter_adhoc_check_can_resolve()
            task.sudo().with_context(**{ADHOC_CONTEXT: True}).write(
                {
                    "quoter_adhoc_state": "rejected",
                    "quoter_adhoc_approved_by": self.env.user.id,
                    "quoter_adhoc_approval_date": fields.Datetime.now(),
                }
            )
            body = _("Tarea Ad Hoc rechazada por %s: no admite carga de horas.") % (
                self.env.user.name
            )
            task._quoter_adhoc_close_activities(body)
            task.message_post(body=body, subtype_xmlid="mail.mt_comment")
        return True
