from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ProjectProject(models.Model):
    _inherit = "project.project"

    is_odoo_project = fields.Boolean(
        string="Proyecto Odoo",
        tracking=True,
        help="Sus horas llevan tipo de hora y fecha de actividad si la "
             "compañía del empleado los exige. Un proyecto sin marcar se "
             "comporta igual.",
    )
    is_rpa_project = fields.Boolean(
        string="Proyecto RPA",
        tracking=True,
        help="Sus horas no llevan tipo de hora ni fecha de actividad, "
             "cualquiera sea el empleado que las cargue.",
    )

    @api.constrains("is_odoo_project", "is_rpa_project")
    def _check_single_hour_classification(self):
        for project in self:
            if project.is_odoo_project and project.is_rpa_project:
                raise ValidationError(_(
                    "El proyecto %s no puede ser Odoo y RPA a la vez."
                ) % project.display_name)

    @api.onchange("is_odoo_project")
    def _onchange_is_odoo_project(self):
        if self.is_odoo_project:
            self.is_rpa_project = False

    @api.onchange("is_rpa_project")
    def _onchange_is_rpa_project(self):
        if self.is_rpa_project:
            self.is_odoo_project = False
