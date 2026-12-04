from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    l10n_ar_is_import_service = fields.Boolean(
        string="Importación de servicios",
        compute="_compute_l10n_ar_is_import_service",
        store=True,
        help="Compra a un proveedor del exterior (responsabilidad AFIP 9) con un tipo "
        "de documento sin código AFIP. Se informa en el TXT de Importaciones de "
        "Servicios del Libro IVA Digital, no en los TXT habituales de compras.",
    )
    l10n_ar_impo_serv_doc_type = fields.Selection(
        [("1", "Factura"), ("2", "Contrato"), ("3", "Otros")],
        string="Tipo de comprobante (Imp. servicios)",
        default="1",
        tracking=True,
    )
    l10n_ar_impo_serv_description = fields.Char(
        string="Descripción (Imp. servicios)",
        size=20,
        tracking=True,
        help="Obligatoria cuando el tipo de comprobante es 'Otros'.",
    )
    l10n_ar_impo_serv_vat_rate = fields.Selection(
        [("1050", "10,5%"), ("2100", "21%")],
        string="Alícuota IVA (Imp. servicios)",
        default="2100",
        tracking=True,
    )
    l10n_ar_impo_serv_tax_date = fields.Date(
        string="Fecha de ingreso del impuesto",
        tracking=True,
    )
    l10n_ar_impo_serv_tax_amount = fields.Monetary(
        string="Impuesto ingresado",
        currency_field="company_currency_id",
        tracking=True,
    )
    l10n_ar_impo_serv_computable_amount = fields.Monetary(
        string="Impuesto computable",
        currency_field="company_currency_id",
        compute="_compute_l10n_ar_impo_serv_computable_amount",
        store=True,
        readonly=False,
        tracking=True,
        help="Por defecto, igual al impuesto ingresado.",
    )
    l10n_ar_impo_serv_payment_ref = fields.Char(
        string="ID del pago / liquidación / constancia",
        size=20,
        tracking=True,
        help="Número de VEP, liquidación de la tarjeta o constancia de percepción.",
    )
    l10n_ar_impo_serv_payment_entity_vat = fields.Char(
        string="CUIT de la entidad de pago",
        tracking=True,
        help="CUIT del banco o de la emisora de la tarjeta que percibió el impuesto. "
        "Se admite con o sin guiones.",
    )

    @api.depends(
        "move_type",
        "l10n_ar_afip_responsibility_type_id",
        "l10n_latam_use_documents",
        "l10n_latam_document_type_id",
    )
    def _compute_l10n_ar_is_import_service(self):
        for move in self:
            move.l10n_ar_is_import_service = bool(
                move.move_type in ("in_invoice", "in_refund")
                and move.l10n_latam_use_documents
                and move.l10n_latam_document_type_id
                and not move.l10n_latam_document_type_id.code
                and move.l10n_ar_afip_responsibility_type_id.code == "9"
            )

    @api.depends("l10n_ar_impo_serv_tax_amount")
    def _compute_l10n_ar_impo_serv_computable_amount(self):
        for move in self:
            move.l10n_ar_impo_serv_computable_amount = move.l10n_ar_impo_serv_tax_amount
