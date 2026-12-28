from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    require_hour_classification = fields.Boolean(
        string="Exigir tipo de hora y fecha de actividad",
        default=False,
        help=(
            "Muestra y exige el tipo de hora y la fecha de actividad en las "
            "horas que cargan los empleados de esta compañía."
        ),
    )
