from odoo import api, models


class ResGroups(models.Model):
    _inherit = "res.groups"

    @api.constrains("users")
    def _check_single_hours_role(self):
        """Also check memberships changed from the group form."""
        role_groups = self.env["res.users"]._get_hours_role_groups()
        if self & role_groups:
            (self & role_groups).users._check_single_hours_role()
