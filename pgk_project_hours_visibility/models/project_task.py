from odoo import api, fields, models

_M = "pgk_project_hours_visibility."
DEVELOPER = _M + "group_role_developer"
DEPLOYER = _M + "group_role_deployer"
FUNCTIONAL = _M + "group_role_functional"

# A field is hidden from the roles that do not own it. Users without a role
# group, and the "Todos" role, keep seeing every field.
DEV_GROUPS = f"!{DEPLOYER},!{FUNCTIONAL}"
DEPLOY_GROUPS = f"!{DEVELOPER},!{FUNCTIONAL}"
FUNCTIONAL_GROUPS = f"!{DEVELOPER},!{DEPLOYER}"
MANAGEMENT_GROUPS = f"!{DEVELOPER},!{DEPLOYER},!{FUNCTIONAL}"

ROLE_HOURS_FIELDS = frozenset({
    "estimated_dev_hours",
    "estimated_deploy_hours",
    "estimated_functional_test_hours",
    "estimated_uat_support_hours",
    "uat_consumed_hours",
    "uat_remaining_hours",
    "config_available_hours",
    "margin_hours",
    "hours_cap",
})


class ProjectTask(models.Model):
    """Restrict the task hours fields to the role that owns them.

    The restriction applies where data leaves the server (read, fields_get,
    views, export, read_group). Caps, consumption and stage controls keep
    reading every value, whatever the role of the user moving the card.
    """

    _inherit = "project.task"

    estimated_dev_hours = fields.Float(groups=DEV_GROUPS)
    estimated_deploy_hours = fields.Float(groups=DEPLOY_GROUPS)
    estimated_functional_test_hours = fields.Float(groups=FUNCTIONAL_GROUPS)
    estimated_uat_support_hours = fields.Float(groups=FUNCTIONAL_GROUPS)
    uat_consumed_hours = fields.Float(groups=FUNCTIONAL_GROUPS)
    uat_remaining_hours = fields.Float(groups=FUNCTIONAL_GROUPS)
    config_available_hours = fields.Float(groups=FUNCTIONAL_GROUPS)
    margin_hours = fields.Float(groups=MANAGEMENT_GROUPS)
    hours_cap = fields.Float(groups=MANAGEMENT_GROUPS)

    def _fetch_field(self, field):
        """Let server-side rules read role fields hidden from the user."""
        if (
            field.name in ROLE_HOURS_FIELDS
            and not self.env.su
            and not self.user_has_groups(field.groups)
        ):
            return super(ProjectTask, self.sudo())._fetch_field(field)
        return super()._fetch_field(field)

    def export_data(self, fields_to_export):
        """Export reads values directly: check the requested fields first."""
        self.check_field_access_rights("read", [
            path.split("/")[0].split(".")[0]
            for path in fields_to_export
            if path.split("/")[0].split(".")[0] in ROLE_HOURS_FIELDS
        ])
        return super().export_data(fields_to_export)

    @api.model
    def read_group(self, domain, fields, groupby, offset=0, limit=None,
                   orderby=False, lazy=True):
        """Aggregates are not checked by Odoo: refuse hidden fields."""
        names = [
            spec.split(":")[-1].split("(")[-1].rstrip(")").strip()
            if "(" in spec else spec.split(":")[0].strip()
            for spec in list(fields or []) + list(
                [groupby] if isinstance(groupby, str) else groupby or []
            )
        ]
        self.check_field_access_rights(
            "read", [name for name in names if name in ROLE_HOURS_FIELDS],
        )
        return super().read_group(
            domain, fields, groupby, offset=offset, limit=limit,
            orderby=orderby, lazy=lazy,
        )
