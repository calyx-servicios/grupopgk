from odoo import _, api, models
from odoo.exceptions import ValidationError

ROLE_GROUP_XMLIDS = (
    "pgk_project_hours_visibility.group_role_developer",
    "pgk_project_hours_visibility.group_role_deployer",
    "pgk_project_hours_visibility.group_role_functional",
    "pgk_project_hours_visibility.group_role_all",
)


class ResUsers(models.Model):
    _inherit = "res.users"

    @api.model
    def _get_hours_role_groups(self):
        groups = self.env["res.groups"]
        for xmlid in ROLE_GROUP_XMLIDS:
            groups |= self.env.ref(xmlid, raise_if_not_found=False) or groups
        return groups

    @api.constrains("groups_id")
    def _check_single_hours_role(self):
        """A user with two roles would see neither: give them "Todos"."""
        role_groups = self._get_hours_role_groups()
        for user in self:
            if len(user.groups_id & role_groups) > 1:
                raise ValidationError(_(
                    "El usuario %s tiene más de un rol de horas de tareas. "
                    "Si cumple varios roles, asignale solo «PM / Líder "
                    "Técnico / Scrum Master (todos)».",
                ) % user.name)
