# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

import json

from lxml import etree

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.osv import expression
from odoo.tools.float_utils import float_compare

def _format_hours(hours):
    """Horas en el formato de pantalla (horas:minutos)."""
    minutes = int(round(hours * 60))
    return "%d:%02d" % (minutes // 60, minutes % 60)


# Contexto técnico con el que el alta del proyecto crea las Tareas Padre.
GENERATION_CONTEXT = "quoter_project_generation"


class ProjectTask(models.Model):
    """Tarea Padre por servicio vendido: guarda el stock de horas de la venta."""

    _inherit = "project.task"

    # Campos de la Tarea Padre que solo carga el alta del proyecto.
    QUOTER_SERVICE_PARENT_LOCKED_FIELDS = {
        "quoter_is_service_parent",
        "quoter_sold_hours",
        "planned_hours",
        "parent_id",
        "project_id",
        "sale_line_id",
        "active",
    }

    quoter_is_service_parent = fields.Boolean(
        string="Tarea Padre de servicio",
        readonly=True,
        copy=False,
        index=True,
        help="Tarea generada por cada servicio de la venta. Sus horas vendidas son "
        "el tope para planificar las subtareas.",
    )
    quoter_sold_hours = fields.Float(
        string="Horas vendidas",
        readonly=True,
        copy=False,
        help="Horas del servicio en la orden de venta. Vienen de la venta y ningún "
        "perfil puede modificarlas.",
    )
    quoter_client_hours = fields.Float(
        string="Horas adicionales del cliente",
        compute="_compute_quoter_client_hours",
        store=True,
        help="Horas que se sumaron a lo vendido por ajustes imputables al cliente, "
        "con aprobación comercial.",
    )
    quoter_hours_cap = fields.Float(
        string="Horas para planificar",
        compute="_compute_quoter_client_hours",
        store=True,
        help="Horas vendidas más las horas adicionales del cliente: el tope para "
        "planificar las subtareas.",
    )
    quoter_parent_request_ids = fields.One2many(
        comodel_name="project.task.hours.request",
        inverse_name="quoter_parent_task_id",
        string="Ajustes de horas del servicio",
    )
    quoter_available_hours = fields.Float(
        string="Horas disponibles para planificar",
        compute="_compute_quoter_available_hours",
        help="Horas vendidas, más las adicionales del cliente, menos las horas "
        "planificadas en las subtareas.",
    )

    @api.depends(
        "quoter_sold_hours",
        "quoter_parent_request_ids.state",
        "quoter_parent_request_ids.quoter_adjustment_reason",
        "quoter_parent_request_ids.quoter_approved_hours",
        "quoter_parent_request_ids.quoter_commercial_approved_by",
    )
    def _compute_quoter_client_hours(self):
        for task in self:
            approved = task.sudo().quoter_parent_request_ids.filtered(
                lambda r: r.state == "approved"
                and r.quoter_adjustment_reason == "client"
                and r.quoter_commercial_approved_by
            )
            task.quoter_client_hours = sum(approved.mapped("quoter_approved_hours"))
            task.quoter_hours_cap = task.quoter_sold_hours + task.quoter_client_hours

    @api.depends("quoter_hours_cap", "subtask_planned_hours")
    def _compute_quoter_available_hours(self):
        for task in self:
            task.quoter_available_hours = (
                task.quoter_hours_cap - task.subtask_planned_hours
                if task.quoter_is_service_parent
                else 0.0
            )

    @api.model
    def fields_view_get(self, view_id=None, view_type="form", toolbar=False, submenu=False):
        res = super().fields_view_get(
            view_id=view_id, view_type=view_type, toolbar=toolbar, submenu=submenu
        )
        if view_type == "form" and "quoter_is_service_parent" in res.get("fields", {}):
            res["arch"] = self._quoter_lock_parent_planned_hours(res["arch"])
        return res

    @api.model
    def _quoter_lock_parent_planned_hours(self, arch):
        """Deja en solo lectura las horas planificadas de la Tarea Padre, y las de
        las tareas fijas de Gerente y Socio y las de otro colaborador para quien no es
        el PM.

        Otros módulos ya condicionan ese campo; se suma la condición a la que traen
        en lugar de pisarla. No se tocan las listas embebidas (subtareas).
        """
        doc = etree.fromstring(arch)
        for node in doc.xpath("//field[@name='planned_hours'][not(ancestor::field)]"):
            modifiers = json.loads(node.get("modifiers") or "{}")
            readonly = modifiers.get("readonly", False)
            if readonly is True:
                continue
            condition = expression.OR(
                [
                    [["quoter_is_service_parent", "=", True]],
                    [
                        ["quoter_fixed_role", "!=", False],
                        ["quoter_is_project_pm", "=", False],
                    ],
                    [["quoter_is_foreign_task", "=", True]],
                ]
            )
            if isinstance(readonly, list) and readonly:
                condition = expression.OR([condition, readonly])
            modifiers["readonly"] = condition
            node.set("modifiers", json.dumps(modifiers))
        return etree.tostring(doc, encoding="unicode")

    def _quoter_is_generation(self):
        return bool(self.env.context.get(GENERATION_CONTEXT))

    @api.model_create_multi
    def create(self, vals_list):
        if not self._quoter_is_generation() and any(
            vals.get("quoter_is_service_parent") or vals.get("quoter_sold_hours")
            for vals in vals_list
        ):
            raise UserError(
                _("Las Tareas Padre de servicio solo se generan desde la venta.")
            )
        return super().create(vals_list)

    def write(self, vals):
        if not self._quoter_is_generation():
            if {"quoter_is_service_parent", "quoter_sold_hours"}.intersection(vals):
                raise UserError(
                    _("Las horas vendidas vienen de la venta y no pueden modificarse.")
                )
            parents = self.filtered("quoter_is_service_parent")
            if parents and self.QUOTER_SERVICE_PARENT_LOCKED_FIELDS.intersection(vals):
                raise UserError(
                    _(
                        "La Tarea Padre «%s» guarda las horas vendidas del servicio: "
                        "no se pueden cambiar sus horas, su proyecto ni su línea de "
                        "venta, ni archivarla. Planifique las horas en sus subtareas."
                    )
                    % parents[0].name
                )
        return super().write(vals)

    def unlink(self):
        if not self._quoter_is_generation() and self.filtered(
            "quoter_is_service_parent"
        ):
            raise UserError(
                _("No se puede eliminar una Tarea Padre con las horas vendidas.")
            )
        return super().unlink()

    def _quoter_service_parent(self):
        """Tarea Padre de servicio de la que cuelga esta tarea (o vacío)."""
        self.ensure_one()
        task = self.sudo().parent_id
        while task and not task.quoter_is_service_parent:
            task = task.parent_id
        return task

    @api.constrains("planned_hours", "parent_id", "active")
    def _check_quoter_sold_hours_cap(self):
        """La suma de horas planificadas en las subtareas (todos los niveles) no
        puede superar las horas vendidas de su Tarea Padre (más las adicionales que
        el cliente aprobó)."""
        parents = self.env["project.task"].sudo()
        for task in self:
            parents |= task._quoter_service_parent()
        Task = self.env["project.task"].sudo()
        for parent in parents:
            descendants = Task.search(
                [("id", "child_of", parent.id), ("id", "!=", parent.id)]
            )
            planned = sum(descendants.mapped("planned_hours"))
            cap = parent.quoter_hours_cap
            if float_compare(planned, cap, precision_digits=2) > 0:
                raise ValidationError(
                    _(
                        "Las horas planificadas en las subtareas (%(planned)s h) "
                        "superan las horas vendidas de la Tarea Padre «%(task)s» "
                        "(%(sold)s h) en %(excess)s h. Reduzca la planificación "
                        "de las subtareas."
                    )
                    % {
                        "planned": _format_hours(planned),
                        "task": parent.name,
                        "sold": _format_hours(cap),
                        "excess": _format_hours(planned - cap),
                    }
                )
