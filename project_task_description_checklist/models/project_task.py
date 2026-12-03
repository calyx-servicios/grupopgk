import unicodedata

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import html2plaintext

TESTING_OK_STAGE_NAME = "testing ok"
TESTING_OK_STAGE_XMLID = "project_task_type_workflow.stage_testing_ok"


def _plain_text(description):
    return html2plaintext(description or "").strip()


def _normalize_stage_name(name):
    normalized = unicodedata.normalize("NFKD", name or "")
    normalized = "".join(
        character for character in normalized if not unicodedata.combining(character)
    )
    return normalized.strip().lower()


class ProjectTask(models.Model):
    _inherit = "project.task"

    acceptance_criteria_ids = fields.One2many(
        comodel_name="project.task.acceptance.criteria",
        inverse_name="task_id",
        string="Criterio de aceptación",
    )
    acceptance_criteria_validated = fields.Boolean(
        string="Checklist de aceptación validado",
        compute="_compute_acceptance_criteria_validated",
        store=True,
    )

    @api.depends("acceptance_criteria_ids.is_validated")
    def _compute_acceptance_criteria_validated(self):
        for task in self:
            lines = task.acceptance_criteria_ids
            task.acceptance_criteria_validated = bool(lines) and all(
                lines.mapped("is_validated")
            )

    @api.model_create_multi
    def create(self, vals_list):
        # Tasks auto-generated from a sale order line (e.g. sale_project) get their
        # content from that line and are exempt from the manual description rule.
        for vals in vals_list:
            if vals.get("sale_line_id"):
                continue
            if not _plain_text(vals.get("description")):
                raise ValidationError(_(
                    "Debe cargar la Descripción (Contexto + Qué hay que desarrollar) "
                    "para poder guardar la tarea."
                ))
        return super().create(vals_list)

    def write(self, vals):
        self._check_stage_change_requires_checklist(vals)
        if "description" in vals:
            new_text = _plain_text(vals.get("description"))
            old_descriptions = {task.id: task.description for task in self}
            for task in self:
                if not new_text and not task._is_generated_by_sale_line():
                    raise ValidationError(_(
                        "Debe cargar la Descripción (Contexto + Qué hay que "
                        "desarrollar) para poder guardar la tarea."
                    ))
            result = super().write(vals)
            for task in self:
                old_description = old_descriptions.get(task.id)
                if _plain_text(old_description) != new_text:
                    task._log_description_change(old_description, vals.get("description"))
            return result
        return super().write(vals)

    def _is_generated_by_sale_line(self):
        """Return whether the sale line created this task.

        Every task of a sold project inherits the project's sale line, so only
        the task the line points to (e.g. the Calyx root) is exempt.
        """
        self.ensure_one()
        if "sale_line_id" not in self._fields:
            return False
        sale_line = self.sudo().sale_line_id
        return bool(
            sale_line
            and "task_id" in sale_line._fields
            and sale_line.task_id == self
        )

    def _check_stage_change_requires_checklist(self, vals):
        # Match the canonical workflow stage by xmlid (survives renames) and any
        # other stage by name; completing the checklist never auto-moves the task.
        if not vals.get("stage_id"):
            return
        target_stage = self.env["project.task.type"].browse(vals["stage_id"])
        canonical_stage = self.env.ref(
            TESTING_OK_STAGE_XMLID, raise_if_not_found=False
        )
        is_testing_ok = (
            bool(canonical_stage) and target_stage == canonical_stage
        ) or _normalize_stage_name(target_stage.name) == TESTING_OK_STAGE_NAME
        if not is_testing_ok:
            return
        blocked = self.filtered(
            lambda task: task.stage_id.id != target_stage.id
            and not task.acceptance_criteria_validated
        )
        if blocked:
            raise UserError(_(
                "No se puede mover a la etapa \"%s\" sin validar el 100%% "
                "del checklist de Criterio de aceptación: %s"
            ) % (target_stage.name, ", ".join(blocked.mapped("name"))))

    def _log_description_change(self, old_description, new_description):
        self.ensure_one()
        # Description stays editable; changes are tracked in the chatter instead of blocked.
        self.message_post(
            body=_(
                "<p><b>Descripción modificada.</b></p>"
                "<p><i>Antes:</i></p>%(old)s"
                "<p><i>Después:</i></p>%(new)s"
            ) % {
                "old": old_description or _("<p><i>(vacía)</i></p>"),
                "new": new_description or _("<p><i>(vacía)</i></p>"),
            },
            subtype_xmlid="mail.mt_note",
        )
