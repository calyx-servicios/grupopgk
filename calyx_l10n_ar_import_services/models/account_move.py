from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    l10n_ar_is_import_service = fields.Boolean(
        string="Comprobante del exterior",
        compute="_compute_l10n_ar_is_import_service",
        store=True,
        help="Compra a un proveedor del exterior (responsabilidad AFIP 9) con un tipo "
        "de documento sin código AFIP (FA-I / NC-I). Se informa en el TXT de "
        "comprobantes de compras del Libro IVA Digital como comprobante C, sin "
        "alícuotas.",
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
