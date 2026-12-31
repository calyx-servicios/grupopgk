# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import html2plaintext

FIXED_ROLES = [("gerente", "Gerente"), ("socio", "Socio")]


class ProjectTask(models.Model):
    """Tareas hijas fijas de Gerente y Socio dentro de una Tarea Padre de servicio.

    El PM reserva en ellas las horas de gerente y socio. Solo el PM las edita; el
    usuario asignado trabaja en ellas (etapa, descripción, carga de horas) pero no
    cambia su planificación; el resto del equipo no puede tocarlas.
    """

    _inherit = "project.task"

    # Lo que define la reserva: solo lo cambia el PM.
    QUOTER_FIXED_PLANNING_FIELDS = {
        "name",
        "planned_hours",
        "user_ids",
        "parent_id",
        "project_id",
        "active",
        "quoter_fixed_role",
        "sale_line_id",
    }

    quoter_fixed_role = fields.Selection(
        selection=FIXED_ROLES,
        string="Tarea fija de",
        readonly=True,
        copy=False,
        index=True,
        help="Tarea hija fija donde el PM reserva las horas de Gerente o Socio. Solo "
        "el PM la edita y solo el usuario asignado le carga horas.",
    )
    quoter_fixed_hours = fields.Float(
        string="Horas reservadas Gerente y Socio",
        compute="_compute_quoter_fixed_hours",
        help="Horas planificadas en las tareas fijas de Gerente y Socio.",
    )
    quoter_team_hours = fields.Float(
        string="Remanente para analistas y asistentes",
        compute="_compute_quoter_fixed_hours",
        help="Horas vendidas menos las horas reservadas en las tareas fijas de "
        "Gerente y Socio.",
    )
    quoter_has_fixed_tasks = fields.Boolean(compute="_compute_quoter_fixed_hours")
    quoter_is_project_pm = fields.Boolean(compute="_compute_quoter_is_project_pm")

    @api.depends(
        "quoter_hours_cap",
        "child_ids.quoter_fixed_role",
        "child_ids.planned_hours",
        "child_ids.active",
    )
    def _compute_quoter_fixed_hours(self):
        for task in self:
            fixed = task.child_ids.filtered("quoter_fixed_role")
            task.quoter_has_fixed_tasks = {r for r, _l in FIXED_ROLES} <= set(
                fixed.mapped("quoter_fixed_role")
            )
            task.quoter_fixed_hours = sum(fixed.mapped("planned_hours"))
            task.quoter_team_hours = (
                task.quoter_hours_cap - task.quoter_fixed_hours
                if task.quoter_is_service_parent
                else 0.0
            )

    @api.depends("project_id.user_id")
    @api.depends_context("uid")
    def _compute_quoter_is_project_pm(self):
        for task in self:
            task.quoter_is_project_pm = task._quoter_user_is_pm(task.project_id)

    # ------------------------------------------------------------------
    # Permisos
    # ------------------------------------------------------------------

    @api.model
    def _quoter_project_pms(self, project):
        project = project.sudo()
        pms = project.user_id
        if "calyx_project_manager_id" in project._fields:
            pms |= project.calyx_project_manager_id
        return pms

    @api.model
    def _quoter_user_is_pm(self, project):
        """PM del proyecto (o administrador del sistema)."""
        if self.env.su or self.env.user.has_group("base.group_system"):
            return True
        return self.env.user in self._quoter_project_pms(project)

    def _quoter_check_fixed_write(self, vals):
        # Cargar partes de horas desde la tarea no es editarla: quién puede cargar
        # lo decide el control de la línea de horas.
        if self.env.su or set(vals) <= {"timesheet_ids"}:
            return
        for task in self.filtered("quoter_fixed_role"):
            changed = set(vals) - {"timesheet_ids"}
            # El editor de texto reenvía la descripción con marcas técnicas aunque
            # no se haya tocado: solo cuenta si cambió el texto.
            if "description" in changed and html2plaintext(
                vals.get("description") or ""
            ).strip() == html2plaintext(task.description or "").strip():
                changed.discard("description")
            if not changed:
                continue
            if self._quoter_user_is_pm(task.project_id):
                continue
            if self.env.user in task.user_ids and not (
                self.QUOTER_FIXED_PLANNING_FIELDS.intersection(changed)
            ):
                continue
            raise AccessError(
                _(
                    "La tarea «%(task)s» es la tarea fija de %(role)s: solo el PM del "
                    "proyecto puede modificarla."
                )
                % {
                    "task": task.name,
                    "role": dict(FIXED_ROLES)[task.quoter_fixed_role],
                }
            )

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            Task = self.env["project.task"].sudo()
            for vals in vals_list:
                if not vals.get("quoter_fixed_role"):
                    continue
                parent = Task.browse(vals.get("parent_id")).exists()
                if not self._quoter_user_is_pm(parent.project_id):
                    raise AccessError(
                        _("Solo el PM del proyecto puede crear las tareas fijas de "
                          "Gerente y Socio.")
                    )
        return super().create(vals_list)

    def write(self, vals):
        if "quoter_fixed_role" in vals and not self.env.su:
            raise UserError(
                _("Las tareas fijas de Gerente y Socio se crean desde la Tarea Padre.")
            )
        self._quoter_check_fixed_write(vals)
        return super().write(vals)

    def unlink(self):
        if not self.env.su:
            for task in self.filtered("quoter_fixed_role"):
                if not self._quoter_user_is_pm(task.project_id):
                    raise AccessError(
                        _(
                            "La tarea «%s» es una tarea fija de Gerente o Socio: solo "
                            "el PM del proyecto puede eliminarla."
                        )
                        % task.name
                    )
        return super().unlink()

    @api.constrains("quoter_fixed_role", "parent_id", "user_ids")
    def _check_quoter_fixed_role(self):
        for task in self.filtered("quoter_fixed_role"):
            if not task.sudo().parent_id.quoter_is_service_parent:
                raise ValidationError(
                    _("Las tareas fijas de Gerente y Socio cuelgan de una Tarea Padre "
                      "de servicio.")
                )
            siblings = task.sudo().parent_id.child_ids.filtered(
                lambda t, task=task: t.quoter_fixed_role == task.quoter_fixed_role
            )
            if len(siblings) > 1:
                raise ValidationError(
                    _("La Tarea Padre «%(parent)s» ya tiene una tarea fija de %(role)s.")
                    % {
                        "parent": task.sudo().parent_id.name,
                        "role": dict(FIXED_ROLES)[task.quoter_fixed_role],
                    }
                )
            if len(task.user_ids) != 1:
                raise ValidationError(
                    _(
                        "La tarea fija de %s debe tener un único usuario asignado: es "
                        "quien carga sus horas."
                    )
                    % dict(FIXED_ROLES)[task.quoter_fixed_role]
                )

    # ------------------------------------------------------------------
    # Alta de las tareas fijas
    # ------------------------------------------------------------------

    def _quoter_fixed_role_default_user(self, role):
        """Gerente: el Gerente Responsable del área. Socio: el socio de la propuesta."""
        self.ensure_one()
        block = self.sudo().project_id.quoter_area_block_id
        if role == "gerente":
            return block.manager_id or self.sudo().project_id.user_id
        return block.order_id.quoter_partner_id

    def _quoter_fixed_role_default_hours(self, label):
        """Horas cotizadas para el rol en la línea de venta (rango «Gerente» o
        «Socio» del cotizador). Sin ese rango, 0."""
        self.ensure_one()
        line = self.sudo().sale_line_id
        if "quoter_range_hour_ids" not in line._fields:
            return 0.0
        rows = line.quoter_range_hour_ids.filtered(
            lambda r: (r.area_range_id.name or "").strip().lower() == label.lower()
        )
        return sum(rows.mapped("hours"))

    def action_quoter_create_fixed_tasks(self):
        """Crea en la Tarea Padre las tareas hijas fijas de Gerente y Socio que
        falten, con el gerente del área y el socio de la propuesta asignados. Las
        horas parten de las cotizadas para cada rol; el PM las ajusta después."""
        for parent in self:
            if not parent.quoter_is_service_parent:
                raise UserError(
                    _("Las tareas fijas se crean desde una Tarea Padre de servicio.")
                )
            if not self._quoter_user_is_pm(parent.project_id):
                raise AccessError(
                    _("Solo el PM del proyecto puede crear las tareas fijas de "
                      "Gerente y Socio.")
                )
            existing = set(parent.sudo().child_ids.mapped("quoter_fixed_role"))
            vals_list = []
            for role, label in FIXED_ROLES:
                if role in existing:
                    continue
                user = parent._quoter_fixed_role_default_user(role)
                if not user:
                    raise UserError(
                        _("No se encontró el %s de la propuesta para asignarle la "
                          "tarea fija.") % label.lower()
                    )
                vals_list.append(
                    {
                        "name": label,
                        "quoter_fixed_role": role,
                        "parent_id": parent.id,
                        "project_id": parent.project_id.id,
                        "partner_id": parent.partner_id.id,
                        "sale_line_id": parent.sale_line_id.id,
                        "company_id": parent.company_id.id,
                        "user_ids": [(6, 0, user.ids)],
                        "planned_hours": parent._quoter_fixed_role_default_hours(
                            label
                        ),
                        "description": _(
                            "<p>Horas de %s reservadas por el PM para el servicio "
                            "«%s».</p>"
                        ) % (label, parent.name),
                    }
                )
            if vals_list:
                self.env["project.task"].sudo().with_context(
                    mail_create_nosubscribe=True
                ).create(vals_list)
        return True
