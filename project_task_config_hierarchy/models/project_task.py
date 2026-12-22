from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.float_utils import float_compare

# Levels with an hours cap of their own. Level 4 uses the hours left in its
# level-three parent.
CAPPED_LEVELS = (1, 2, 3)
# Levels whose cap is split among their children.
DISTRIBUTING_LEVELS = (1, 2)
# Levels that accept timesheets.
CHARGEABLE_LEVELS = (3, 4)


class ProjectTask(models.Model):
    """Enforce the Configuraciones task hierarchy and its cascading caps.

    Level 1 comes from the sale order, level 2 groups modules, level 3 holds
    the functional or development work and level 4 holds adjustments. Every
    child cap and every charged hour must fit in the cap of its ancestors.
    """

    _inherit = "project.task"

    config_level = fields.Integer(
        string="Nivel de Configuración",
        compute="_compute_config_level",
        store=True,
        recursive=True,
    )
    config_available_hours = fields.Float(
        string="Horas disponibles",
        compute="_compute_config_hours",
        help="Tope menos las horas cargadas en la tarea y sus subtareas. "
             "En el nivel 4 se muestran las horas disponibles de su tarea "
             "de nivel 3.",
    )
    config_unallocated_hours = fields.Float(
        string="Horas sin repartir",
        compute="_compute_config_hours",
        help="Tope menos la suma de los topes de las tareas hijas.",
    )
    config_can_edit_cap = fields.Boolean(
        compute="_compute_config_can_edit_cap",
    )

    @api.depends(
        "is_calyx_sale_root",
        "parent_id",
        "parent_id.config_level",
    )
    def _compute_config_level(self):
        """Compute hierarchy depth for Calyx roots and their descendants."""
        for task in self:
            if task.is_calyx_sale_root:
                task.config_level = 1
            elif task.parent_id.config_level:
                task.config_level = task.parent_id.config_level + 1
            else:
                task.config_level = 0

    @api.depends("config_level", "hours_cap", "parent_id", "child_ids.hours_cap")
    def _compute_config_hours(self):
        """Show available and not yet distributed hours per level."""
        for task in self:
            task.config_available_hours = 0.0
            task.config_unallocated_hours = 0.0
            if task.config_level in CAPPED_LEVELS:
                task.config_available_hours = task._get_config_available()
            elif task.config_level == 4:
                task.config_available_hours = (
                    task.parent_id.sudo()._get_config_available()
                )
            if task.config_level in DISTRIBUTING_LEVELS:
                task.config_unallocated_hours = task.hours_cap - sum(
                    task.sudo().child_ids.mapped("hours_cap")
                )

    @api.depends("config_level", "project_id", "task_type")
    @api.depends_context("uid")
    def _compute_config_can_edit_cap(self):
        """Expose cap editing according to the level and the user's role."""
        for task in self:
            task.config_can_edit_cap = task._config_can_edit_cap(
                task.config_level, task.project_id, task.task_type,
            )

    def _get_config_available(self):
        """Return this capped task's cap minus the hours of its subtree."""
        self.ensure_one()
        task = self._origin
        if not task:
            return self.hours_cap
        return self.hours_cap - task.sudo()._get_budget_consumed_hours()

    def _get_configuration_root(self):
        """Return the Calyx root task containing this task, if any.

        Ancestors can be hidden by record rules (restricted Funcional and
        Developer users only see their own tasks), so the walk and the
        returned root use sudo. Callers must only read from it.
        """
        self.ensure_one()
        task = self.sudo()
        while task and not task.is_calyx_sale_root:
            task = task.parent_id
        return task or self.env["project.task"].sudo()

    def _get_configuration_chain(self):
        """Return this task and its ancestors that carry a cap, bottom-up.

        Uses sudo for the same reason as _get_configuration_root.
        """
        self.ensure_one()
        chain = []
        task = self.sudo()
        while task and task.config_level:
            if task.config_level in CAPPED_LEVELS:
                chain.append(task)
            task = task.parent_id
        return chain

    def _is_configuration_manager(self, project):
        """Check project PM or project-manager group membership."""
        if self.env.su or self.env.user.has_group("project.group_project_manager"):
            return True
        manager = (
            project.sudo().calyx_project_manager_id
            if "calyx_project_manager_id" in project._fields
            else self.env["res.users"]
        )
        return bool(manager and manager == self.env.user)

    def _is_project_functional(self, project):
        """Check whether the user has the Funcional role in the project."""
        return self.env.user in project.sudo().workflow_functional_ids

    def _config_can_edit_cap(self, level, project, task_type):
        """Return whether the current user can set the cap of a level.

        Level 1 comes from the sale order and only grows with approved
        additional hours. The PM sets levels 2 and 3; the project's Funcional
        also sets level 3 on Gestión/Funcional tasks.
        """
        if self.env.su:
            return True
        if level not in (2, 3):
            return False
        if self._is_configuration_manager(project):
            return True
        return bool(
            level == 3
            and task_type == "functional"
            and self._is_project_functional(project)
        )

    def _config_can_request_hours(self):
        """Return whether the user can request hours from this level 3.

        Allowed: the project PM, users assigned to the task or to its level-4
        subtasks, and the project's Funcional and Developer roles.
        """
        self.ensure_one()
        if self.env.su:
            return True
        task = self.sudo()
        project = task.project_id
        user = self.env.user
        if self._is_configuration_manager(project):
            return True
        if user in task.user_ids or user in task.child_ids.mapped("user_ids"):
            return True
        return (
            user in project.workflow_functional_ids
            or user in project.workflow_developer_ids
        )

    def _check_config_allocation(self):
        """Keep the sum of the children's caps within this task's cap."""
        for task in self.sudo():
            if task.config_level not in DISTRIBUTING_LEVELS:
                continue
            allocated = sum(task.child_ids.mapped("hours_cap"))
            if float_compare(
                allocated, task.hours_cap, precision_digits=2,
            ) > 0:
                raise ValidationError(_(
                    "La suma de los topes de las tareas hijas de «%(task)s» "
                    "(%(allocated)s hs) supera su tope de %(cap)s hs."
                ) % {
                    "task": task.name,
                    "allocated": allocated,
                    "cap": task.hours_cap,
                })

    def _check_config_consumption(self):
        """Keep the hours charged in each capped ancestor within its cap."""
        checked = self.env["project.task"]
        for task in self:
            for node in task._get_configuration_chain():
                if node in checked:
                    continue
                checked |= node
                consumed = node._get_budget_consumed_hours()
                if float_compare(
                    consumed, node.hours_cap, precision_digits=2,
                ) > 0:
                    raise UserError(_(
                        "La carga supera las horas disponibles de "
                        "«%(task)s» (tope: %(cap)s hs, consumido: "
                        "%(consumed)s hs)."
                    ) % {
                        "task": node.name,
                        "cap": node.hours_cap,
                        "consumed": consumed,
                    })

    def _validate_configuration_caps(self):
        """Check allocation and consumption along each task's ancestors."""
        nodes = self.env["project.task"].sudo()
        for task in self:
            for node in task._get_configuration_chain():
                nodes |= node
        nodes._check_config_allocation()
        self._check_config_consumption()

    def _check_config_parent_has_hours(self, parent):
        """Reject a new level 4 under a level 3 without available hours."""
        parent = parent.sudo()
        if parent.config_level == 3 and float_compare(
            parent._get_config_available(), 0.0, precision_digits=2,
        ) <= 0:
            raise ValidationError(_(
                "La tarea «%s» no tiene horas disponibles: no se pueden "
                "abrir subtareas. Solicite horas adicionales desde ella."
            ) % parent.name)

    @api.model_create_multi
    def create(self, vals_list):
        """Check role, cap and available hours for each new hierarchy task."""
        Task = self.env["project.task"].sudo()
        for values in vals_list:
            parent = Task.browse(values.get("parent_id")).exists()
            if not parent.config_level:
                continue
            level = parent.config_level + 1
            if level in (2, 3):
                if not self._config_can_edit_cap(
                    level, parent.project_id, values.get("task_type"),
                ):
                    raise AccessError(_(
                        "Solo el PM del proyecto puede crear módulos y "
                        "tareas de nivel 3 en Configuraciones. El "
                        "Funcional también puede crear tareas de nivel 3 "
                        "de tipo Gestión/Funcional."
                    ))
                if float_compare(
                    values.get("hours_cap", 0.0), 0.0, precision_digits=2,
                ) <= 0:
                    raise ValidationError(_(
                        "Las tareas de nivel %s deben tener un tope de horas "
                        "mayor que cero."
                    ) % level)
            elif level == 4:
                self._check_config_parent_has_hours(parent)
        tasks = super().create(vals_list)
        tasks.filtered("config_level")._validate_configuration_caps()
        return tasks

    def write(self, values):
        """Protect hierarchy caps by role and validate the cascade."""
        hierarchy_tasks = self.filtered("config_level")
        workflow = self.env.context.get("hours_request_workflow")
        if "hours_cap" in values and hierarchy_tasks and not workflow:
            for task in hierarchy_tasks:
                if float_compare(
                    values["hours_cap"] or 0.0, task.hours_cap,
                    precision_digits=2,
                ) == 0:
                    continue
                if task.config_level == 1 and not self.env.su:
                    raise AccessError(_(
                        "El tope del nivel 1 viene de la orden de venta: "
                        "solo se amplía con horas adicionales aprobadas."
                    ))
                if task.config_level in (2, 3) and not self._config_can_edit_cap(
                    task.config_level,
                    task.project_id,
                    values.get("task_type", task.task_type),
                ):
                    raise AccessError(_(
                        "El tope de los módulos (nivel 2) lo ajusta el PM. "
                        "El de las tareas de nivel 3 lo ajusta el PM, o "
                        "también el Funcional si la tarea es de tipo "
                        "Gestión/Funcional."
                    ))
        if values.get("parent_id"):
            target_parent = self.env["project.task"].sudo().browse(
                values["parent_id"]
            ).exists()
            if (
                hierarchy_tasks
                and target_parent.config_level
                and not self._is_configuration_manager(
                    target_parent.project_id
                )
            ):
                raise AccessError(_(
                    "Solo el PM del proyecto puede reorganizar tareas de "
                    "Configuraciones."
                ))
            if self.filtered(lambda task: task.parent_id != target_parent):
                self._check_config_parent_has_hours(target_parent)
        # A higher cap cannot cause overconsumption, and it must not block
        # approvals on branches that were already over their cap.
        reduced = self.filtered(lambda task: (
            "hours_cap" in values
            and float_compare(
                values["hours_cap"] or 0.0, task.hours_cap,
                precision_digits=2,
            ) < 0
        ))
        result = super().write(values)
        if {"parent_id", "hours_cap", "active"}.intersection(values):
            self._check_configuration_hierarchy()
            hierarchy = self.filtered("config_level")
            nodes = self.env["project.task"].sudo()
            for task in hierarchy:
                nodes |= self.browse(
                    [node.id for node in task._get_configuration_chain()]
                ).sudo()
            nodes._check_config_allocation()
            if {"parent_id", "active"}.intersection(values):
                hierarchy._check_config_consumption()
            else:
                reduced.filtered("config_level")._check_config_consumption()
        return result

    @api.constrains("parent_id", "is_calyx_sale_root", "config_level", "hours_cap")
    def _check_configuration_hierarchy(self):
        """Reject depth five and invalid caps per level."""
        for task in self:
            if task.config_level > 4:
                raise ValidationError(_(
                    "No se pueden crear subtareas dentro del nivel 4 de "
                    "Configuraciones."
                ))
            if task.config_level in CAPPED_LEVELS and task.hours_cap < 0:
                raise ValidationError(_(
                    "El tope de horas no puede ser negativo."
                ))
            if task.config_level in (2, 3) and float_compare(
                task.hours_cap,
                0.0,
                precision_digits=2,
            ) <= 0:
                raise ValidationError(_(
                    "Las tareas de nivel %s deben tener un tope de horas "
                    "mayor que cero."
                ) % task.config_level)
            if task.config_level == 4 and task.hours_cap:
                raise ValidationError(_(
                    "Las subtareas de nivel 4 no tienen un tope propio: "
                    "usan las horas disponibles de su tarea de nivel 3."
                ))

    # Additional hours requested from level 3

    @api.depends(
        "parent_id", "task_type", "hours_cap", "estimated_dev_hours",
        "estimated_deploy_hours", "estimated_functional_test_hours",
        "margin_hours", "config_level", "project_id", "user_ids",
        "child_ids.user_ids",
    )
    @api.depends_context("uid")
    def _compute_can_request_additional_hours(self):
        """Also offer the request on level 3 to its PM, assignees and roles."""
        super()._compute_can_request_additional_hours()
        for task in self.filtered(lambda rec: rec.config_level == 3):
            task.can_request_additional_hours = (
                task._config_can_request_hours()
            )

    def _prepare_hours_request_vals(self, vals):
        """Turn a level-3 request into a cap extension of that task."""
        result = super()._prepare_hours_request_vals(vals)
        if result is not None or self.config_level != 3:
            return result
        if not self._config_can_request_hours():
            raise AccessError(_(
                "Solo el PM, los asignados a la tarea o a sus subtareas y "
                "los roles Funcional o Desarrollador del proyecto pueden "
                "solicitar horas adicionales."
            ))
        task = self.sudo()
        consumed = task._get_budget_consumed_hours()
        if float_compare(consumed, task.hours_cap, precision_digits=2) < 0:
            raise UserError(_(
                "Las horas de «%(task)s» todavía no se agotaron "
                "(%(consumed)s de %(cap)s hs)."
            ) % {
                "task": task.name,
                "consumed": consumed,
                "cap": task.hours_cap,
            })
        return {
            "global_cap_request": True,
            "margin_authorization": False,
            "segment": False,
            "previous_hours_cap": task.hours_cap,
        }

    def _apply_approved_hours_request(self, request):
        """Extend levels 1, 2 and 3 so the cascade stays consistent."""
        if self.config_level != 3:
            return super()._apply_approved_hours_request(request)
        chain = self._get_configuration_chain()
        self.env.cr.execute(
            "SELECT id FROM project_task WHERE id IN %s FOR UPDATE",
            [tuple(sorted(node.id for node in chain))],
        )
        self.env["project.task"].invalidate_cache(["hours_cap"])
        for node in reversed(chain):
            node.with_context(hours_request_workflow=True).write({
                "hours_cap": node.hours_cap + request.requested_hours,
            })
        return True

    def _uses_segment_caps(self):
        """Levels 1 to 3 are limited by their own cap, not by segments."""
        if self.config_level in CAPPED_LEVELS:
            return False
        return super()._uses_segment_caps()
