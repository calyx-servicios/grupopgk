# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    quoter_default_pricelist_id = fields.Many2one(
        comodel_name="product.pricelist",
        string="Tarifa por defecto (cotizador)",
        config_parameter="quoter.default_pricelist_id",
    )
    quoter_default_payment_term_id = fields.Many2one(
        comodel_name="account.payment.term",
        string="Plazo de pago por defecto (cotizador)",
        config_parameter="quoter.default_payment_term_id",
    )
    quoter_default_team_id = fields.Many2one(
        comodel_name="crm.team",
        string="Equipo de ventas por defecto (cotizador)",
        config_parameter="quoter.default_team_id",
    )
    quoter_report_company_id = fields.Many2one(
        comodel_name="res.company",
        string="Compañía del informe PDF (cotizador)",
        config_parameter="quoter.report_company_id",
        help="Logo y membrete del PDF interno. Use Paludi Gonzalez Y Asociados "
        "aunque la cotización pertenezca a otra compañía del grupo.",
    )
    quoter_unanswered_proposal_days = fields.Integer(
        string="Días sin respuesta del cliente",
        config_parameter="quoter.unanswered_proposal_days",
        default=30,
        help="Días en Enviada al Cliente a partir de los cuales se genera una actividad "
        "de seguimiento para Contratos. Con 0 no se generan alertas.",
    )
