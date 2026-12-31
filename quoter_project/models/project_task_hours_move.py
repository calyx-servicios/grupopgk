# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.float_utils import float_compare, float_is_zero

from .project_task import _format_hours


class QuoterTaskHoursMove(models.Model):
    """Registro de cada reasignación de horas planificadas entre tareas propias."""

    _name = "quoter.task.hours.move"
    _description = "Reasignación de horas entre tareas propias"
    _order = "create_date desc, id desc"

    user_id = fields.Many2one(
        comodel_name="res.users", string="Movido por", required=True, readonly=True
    )
    source_task_id = fields.Many2one(
        comodel_name="project.task", string="Desde la tarea", required=True, readonly=True
    )
    target_task_id = fields.Many2one(
        comodel_name="project.task", string="Hacia la tarea", required=True, readonly=True
    )
    parent_task_id = fields.Many2one(
        comodel_name="project.task",
        string="Tarea Padre",
        required=True,
        readonly=True,
        index=True,
    )
    project_id = fields.Many2one(
        related="parent_task_id.project_id", string="Proyecto", store=True
    )
    hours = fields.Float(string="Horas movidas", required=True, readonly=True)
    source_hours_before = fields.Float(string="Origen antes", readonly=True)
    target_hours_before = fields.Float(string="Destino antes", readonly=True)
    create_date = fields.Datetime(string="Fecha", readonly=True)


class ProjectTask(models.Model):
    _inherit = "project.task"

    quoter_can_move_hours = fields.Boolean(
        compute="_compute_quoter_own_tasks",
        help="El usuario tiene otra tarea propia en la misma Tarea Padre.",
    )
    quoter_is_single_own_task = fields.Boolean(
        compute="_compute_quoter_own_tasks",
        help="Es la única tarea del usuario en la Tarea Padre.",
    )
    quoter_is_foreign_task = fields.Boolean(
        compute="_compute_quoter_is_foreign_task",
        string="Tarea de otro colaborador",
        help="La tarea de un servicio está asignada a otro colaborador y el usuario no "
        "es el PM: no puede cargarle horas ni cambiar sus horas planificadas.",
    )
    quoter_hours_move_count = fields.Integer(compute="_compute_quoter_hours_move_count")

    # ------------------------------------------------------------------
    # Tareas propias dentro de la Tarea Padre
    # ------------------------------------------------------------------

    def _quoter_is_movable(self):
        """Tarea de un colaborador dentro de una Tarea Padre (no la Tarea Padre ni
        las tareas fijas de Gerente y Socio, que maneja el PM)."""
        self.ensure_one()
        return bool(
            not self.quoter_is_service_parent
            and not self.quoter_fixed_role
            and self._quoter_service_parent()
        )

    def _quoter_team_tasks(self):
        """Tareas del equipo en la misma Tarea Padre (sin la Tarea Padre ni las fijas)."""
        self.ensure_one()
        parent = self._quoter_service_parent()
        if not parent:
            return self.env["project.task"]
        return (
            self.env["project.task"]
            .sudo()
            .search(
                [
                    ("id", "child_of", parent.id),
                    ("id", "!=", parent.id),
                    ("quoter_fixed_role", "=", False),
                ]
            )
        )

    def _quoter_move_candidates(self):
        """Tareas hacia las que el usuario puede mover horas desde esta: las propias o,
        para el PM, las de todo el equipo."""
        self.ensure_one()
        if self._quoter_user_is_pm(self.project_id):
            return self._quoter_team_tasks() - self
        return self._quoter_own_tasks() - self

    def _quoter_own_tasks(self, user=None):
        """Tareas del usuario en la misma Tarea Padre (incluida esta)."""
        self.ensure_one()
        user = user or self.env.user
        parent = self._quoter_service_parent()
        if not parent:
            return self.env["project.task"]
        return (
            self.env["project.task"]
            .sudo()
            .search(
                [
                    ("id", "child_of", parent.id),
                    ("id", "!=", parent.id),
                    ("user_ids", "in", user.ids),
                    ("quoter_fixed_role", "=", False),
                ]
            )
        )

    @api.depends("user_ids", "parent_id", "quoter_fixed_role")
    @api.depends_context("uid")
    def _compute_quoter_own_tasks(self):
        for task in self:
            can_move = single = False
            if isinstance(task.id, int) and task._quoter_is_movable():
                if self.env.user in task.user_ids:
                    count = len(task._quoter_own_tasks())
                    can_move = count > 1
                    single = count == 1
                # El PM redistribuye entre colaboradores (rol de gestión).
                if not can_move and task._quoter_user_is_pm(task.project_id):
                    can_move = bool(task._quoter_move_candidates())
            task.quoter_can_move_hours = can_move
            task.quoter_is_single_own_task = single

    def _compute_quoter_hours_move_count(self):
        Move = self.env["quoter.task.hours.move"].sudo()
        for task in self:
            task.quoter_hours_move_count = (
                Move.search_count(task._quoter_hours_move_domain())
                if isinstance(task.id, int)
                else 0
            )

    def _quoter_hours_move_domain(self):
        self.ensure_one()
        return [
            "|",
            "|",
            ("source_task_id", "=", self.id),
            ("target_task_id", "=", self.id),
            ("parent_task_id", "=", self.id),
        ]

    def _quoter_is_finished(self):
        self.ensure_one()
        stage = self.stage_id
        return bool(
            self.is_closed
            or (stage and stage.get_timesheet_stage_type() == "done")
        )

    # ------------------------------------------------------------------
    # Horas de tareas ajenas
    # ------------------------------------------------------------------

    @api.depends("user_ids", "parent_id", "quoter_fixed_role")
    @api.depends_context("uid")
    def _compute_quoter_is_foreign_task(self):
        for task in self:
            task.quoter_is_foreign_task = bool(
                isinstance(task.id, int)
                and task._quoter_is_movable()
                and self.env.user not in task.user_ids
                and not task._quoter_user_is_pm(task.project_id)
            )

    def _quoter_check_team_planning(self, vals):
        """En las tareas del equipo de un servicio, solo el PM redistribuye horas entre
        colaboradores: nadie más cambia las horas planificadas de una tarea ajena ni
        pasa a otro una tarea con horas."""
        if self.env.su or not {"planned_hours", "user_ids"}.intersection(vals):
            return
        user = self.env.user
        for task in self:
            if not isinstance(task.id, int) or not task._quoter_is_movable():
                continue
            if task._quoter_user_is_pm(task.project_id):
                continue
            if "planned_hours" in vals and user not in task.user_ids:
                raise AccessError(
                    _(
                        "La tarea «%(task)s» está asignada a %(assigned)s: no puede "
                        "cambiar sus horas planificadas. Solo el PM redistribuye horas "
                        "entre colaboradores."
                    )
                    % {
                        "task": task.name,
                        "assigned": ", ".join(task.user_ids.mapped("name"))
                        or _("nadie"),
                    }
                )
            if "user_ids" in vals and task.planned_hours:
                new_users = self._fields["user_ids"].convert_to_cache(
                    vals["user_ids"], task
                )
                if set(new_users) != set(task.user_ids.ids):
                    raise AccessError(
                        _(
                            "La tarea «%s» tiene horas planificadas: solo el PM puede "
                            "cambiar a quién está asignada."
                        )
                        % task.name
                    )

    def write(self, vals):
        self._quoter_check_team_planning(vals)
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            Task = self.env["project.task"].sudo()
            for vals in vals_list:
                parent = Task.browse(vals.get("parent_id")).exists()
                if not parent or not vals.get("planned_hours"):
                    continue
                service = parent if parent.quoter_is_service_parent else (
                    parent._quoter_service_parent()
                )
                if not service or self._quoter_user_is_pm(service.project_id):
                    continue
                users = self._fields["user_ids"].convert_to_cache(
                    vals.get("user_ids") or [], Task.browse()
                )
                if set(users) - {self.env.user.id}:
                    raise AccessError(
                        _(
                            "Solo el PM puede crear tareas con horas planificadas para "
                            "otro colaborador."
                        )
                    )
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Mover horas
    # ------------------------------------------------------------------

    def action_quoter_open_move_hours(self):
        self.ensure_one()
        if not self.quoter_can_move_hours:
            raise UserError(
                _(
                    "Para mover horas necesita otra tarea asignada a usted en la misma "
                    "Tarea Padre. Si tiene una sola, use «Solicitar horas adicionales»."
                )
            )
        title = (
            _("Redistribuir horas del equipo")
            if self._quoter_user_is_pm(self.project_id)
            else _("Mover horas entre mis tareas")
        )
        return {
            "type": "ir.actions.act_window",
            "name": title,
            "res_model": "quoter.task.hours.move.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_source_task_id": self.id},
        }

    def action_quoter_view_hours_moves(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Movimientos de horas"),
            "res_model": "quoter.task.hours.move",
            "view_mode": "tree,form",
            "domain": self._quoter_hours_move_domain(),
        }

    @api.model
    def _quoter_move_hours(self, source, target, hours):
        """Mueve horas planificadas de una tarea propia a otra de la misma Tarea Padre.
        El PM puede moverlas entre tareas de distintos colaboradores.

        Sin aprobación: el total planificado del servicio no cambia.
        """
        user = self.env.user
        is_pm = self._quoter_user_is_pm(source.project_id)
        precision = 2
        if float_compare(hours, 0.0, precision_digits=precision) <= 0:
            raise UserError(_("Indique cuántas horas quiere mover."))
        if source == target:
            raise UserError(_("Elija una tarea de destino distinta de la de origen."))
        for task in source | target:
            if not task._quoter_is_movable():
                raise UserError(
                    _(
                        "«%s» no admite reasignación: solo se mueven horas entre tareas "
                        "del equipo dentro de una Tarea Padre (las tareas fijas de "
                        "Gerente y Socio las maneja el PM)."
                    )
                    % task.name
                )
            if not is_pm and user not in task.user_ids:
                raise UserError(
                    _(
                        "Solo puede mover horas entre tareas asignadas a usted: «%(task)s» "
                        "está asignada a %(assigned)s. Para redistribuir horas entre "
                        "colaboradores, hable con el PM."
                    )
                    % {
                        "task": task.name,
                        "assigned": ", ".join(task.user_ids.mapped("name"))
                        or _("nadie"),
                    }
                )
        parent = source._quoter_service_parent()
        if target._quoter_service_parent() != parent:
            raise UserError(
                _("Las dos tareas tienen que estar dentro de la misma Tarea Padre.")
            )
        if source._quoter_is_finished():
            raise UserError(
                _("No se pueden tomar horas de «%s» porque está Finalizada.")
                % source.name
            )
        # No se puede dejar el origen por debajo de lo ya consumido.
        movable = source.planned_hours - source.effective_hours
        if float_compare(hours, movable, precision_digits=precision) > 0:
            raise UserError(
                _(
                    "«%(task)s» tiene %(free)s h planificadas sin consumir: no se pueden "
                    "mover %(hours)s h."
                )
                % {
                    "task": source.name,
                    "free": _format_hours(max(movable, 0.0)),
                    "hours": _format_hours(hours),
                }
            )
        values = {
            "user_id": user.id,
            "source_task_id": source.id,
            "target_task_id": target.id,
            "parent_task_id": parent.id,
            "hours": hours,
            "source_hours_before": source.planned_hours,
            "target_hours_before": target.planned_hours,
        }
        # El colaborador ya fue validado: se escribe como sistema para no depender de
        # permisos de edición de otros módulos sobre las horas planificadas.
        source.sudo().write({"planned_hours": source.planned_hours - hours})
        target.sudo().write({"planned_hours": target.planned_hours + hours})
        move = self.env["quoter.task.hours.move"].sudo().create(values)
        body = _(
            "%(user)s movió %(hours)s h de «%(source)s» a «%(target)s»."
        ) % {
            "user": user.name,
            "hours": _format_hours(hours),
            "source": source.name,
            "target": target.name,
        }
        for task in source | target:
            task.sudo().message_post(body=body)
        if float_is_zero(source.planned_hours, precision_digits=precision):
            source.sudo().message_post(body=_("La tarea quedó sin horas planificadas."))
        return move

    # ------------------------------------------------------------------
    # Solicitar horas adicionales (una sola tarea propia)
    # ------------------------------------------------------------------

    @api.depends(
        "parent_id",
        "task_type",
        "hours_cap",
        "estimated_dev_hours",
        "estimated_deploy_hours",
        "estimated_functional_test_hours",
        "margin_hours",
        "user_ids",
    )
    @api.depends_context("uid")
    def _compute_can_request_additional_hours(self):
        super()._compute_can_request_additional_hours()
        for task in self:
            if isinstance(task.id, int) and task._quoter_service_parent():
                # En las tareas de un servicio PGK: solo con una única tarea propia.
                task.can_request_additional_hours = task.quoter_is_single_own_task

    def _prepare_hours_request_vals(self, vals):
        """Solicitud sobre una tarea de un servicio: pide más horas planificadas para
        esa tarea (no amplía el tope de horas del desarrollo Calyx)."""
        if self._quoter_service_parent() and not self.quoter_is_service_parent:
            return {
                "quoter_task_request": True,
                "segment": False,
                "global_cap_request": False,
                "margin_authorization": False,
                "previous_hours_cap": self.planned_hours,
                "quoter_parent_task_id": self._quoter_service_parent().id,
            }
        return super()._prepare_hours_request_vals(vals)


class ProjectTaskHoursRequest(models.Model):
    _inherit = "project.task.hours.request"

    quoter_task_request = fields.Boolean(
        string="Horas para una tarea del servicio",
        readonly=True,
        copy=False,
        help="Pide más horas planificadas para una tarea dentro de una Tarea Padre.",
    )
