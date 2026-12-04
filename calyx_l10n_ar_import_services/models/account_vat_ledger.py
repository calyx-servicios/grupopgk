import base64
import re

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_is_zero

IMPORT_SERVICES_RECORD_LENGTH = 211


class AccountVatLedger(models.Model):
    _inherit = "account.vat.ledger"

    REGINFO_CV_COMPRAS_IMPO_SERVICIOS = fields.Text(
        "REGINFO_CV_COMPRAS_IMPO_SERVICIOS",
        readonly=True,
    )
    import_services_file = fields.Binary(
        compute="_compute_files",
        string="Importaciones de servicios",
    )
    import_services_filename = fields.Char(
        compute="_compute_files",
    )

    @api.depends("REGINFO_CV_COMPRAS_IMPO_SERVICIOS")
    def _compute_files(self):
        super()._compute_files()
        for rec in self:
            if rec.REGINFO_CV_COMPRAS_IMPO_SERVICIOS:
                rec.import_services_filename = "Import_Services_%s_%s.txt" % (
                    rec.type,
                    rec.date_to,
                )
                rec.import_services_file = base64.b64encode(
                    rec.REGINFO_CV_COMPRAS_IMPO_SERVICIOS.encode(
                        "ISO-8859-1", errors="replace"
                    )
                )
            else:
                rec.import_services_file = False
                rec.import_services_filename = False

    # ------------------------------------------------------------------
    # Selección de comprobantes
    # ------------------------------------------------------------------

    def _get_import_services_invoices(self):
        """Facturas de importación de servicios a informar, con su monto neto
        en moneda original.

        Las notas de crédito no se informan: el diseño de ARCA no admite
        importes negativos. Una factura revertida por completo por notas de
        crédito publicadas no se informa; si la reversión es parcial se informa
        por el neto.

        :return: (lista de tuplas (factura, monto neto), lista de avisos)
        """
        self.ensure_one()
        invoices = self.env["account.move"].search(
            [
                ("id", "in", self.invoice_ids.mapped("move_id").ids),
                ("l10n_ar_is_import_service", "=", True),
                ("move_type", "=", "in_invoice"),
            ],
            order="invoice_date asc, name asc, id asc",
        )
        res = []
        warnings = []
        for inv in invoices:
            refunds = inv.reversal_move_id.filtered(lambda m: m.state == "posted")
            net_amount = inv.amount_total - sum(refunds.mapped("amount_total"))
            if refunds and (
                net_amount < 0
                or float_is_zero(net_amount, precision_rounding=inv.currency_id.rounding)
            ):
                continue
            if refunds:
                warnings.append(
                    _("%(invoice)s: revertida en parte por %(refunds)s, se informa el neto %(amount)s %(currency)s")
                    % {
                        "invoice": inv.display_name,
                        "refunds": ", ".join(refunds.mapped("display_name")),
                        "amount": net_amount,
                        "currency": inv.currency_id.name,
                    }
                )
            res.append((inv, net_amount))
        return res, warnings

    # ------------------------------------------------------------------
    # Armado de registros
    # ------------------------------------------------------------------

    @api.model
    def _get_import_services_provider_ids(self, partner):
        """Devuelve (CUIT del prestador, NIF del prestador).

        Si el partner está identificado con CUIT, se informa ese CUIT y el NIF
        queda vacío. Si no, se informa el CUIT genérico de su país (persona
        jurídica o física) y su identificación fiscal como NIF.
        """
        partner = partner.commercial_partner_id
        vat = partner.vat or ""
        if partner.l10n_latam_identification_type_id.l10n_ar_afip_code == "80":
            return re.sub("[^0-9]", "", vat), ""
        country = partner.country_id
        cuit = (
            country.l10n_ar_legal_entity_vat
            if partner.is_company
            else country.l10n_ar_natural_vat
        ) or ""
        return re.sub("[^0-9]", "", cuit), vat

    def _get_import_services_missing_data(self, inv):
        """Lista de datos que faltan para informar la factura."""
        missing = []
        cuit, _nif = self._get_import_services_provider_ids(inv.partner_id)
        if len(cuit) != 11:
            missing.append(
                _("CUIT del prestador (identificar con CUIT o cargar el país del proveedor)")
            )
        if not inv.currency_id.l10n_ar_afip_code:
            missing.append(_("código AFIP de la moneda %s") % inv.currency_id.name)
        if inv.l10n_ar_impo_serv_doc_type == "3" and not inv.l10n_ar_impo_serv_description:
            missing.append(_("descripción (tipo de comprobante 'Otros')"))
        if not inv.l10n_ar_impo_serv_tax_date:
            missing.append(_("fecha de ingreso del impuesto"))
        if not inv.l10n_ar_impo_serv_tax_amount:
            missing.append(_("impuesto ingresado"))
        if not inv.l10n_ar_impo_serv_payment_ref:
            missing.append(_("ID del pago / liquidación / constancia"))
        entity_vat = re.sub("[^0-9]", "", inv.l10n_ar_impo_serv_payment_entity_vat or "")
        if len(entity_vat) != 11:
            missing.append(_("CUIT de la entidad de pago (11 dígitos)"))
        return missing

    def _get_import_services_row(self, inv, amount):
        """Registro de 211 posiciones según el diseño
        LIBRO_IVA_DIGITAL_IMPORTACION_SERVICIOS_CREDITO_FISCAL."""
        self.ensure_one()
        cuit, nif = self._get_import_services_provider_ids(inv.partner_id)
        doc_type = inv.l10n_ar_impo_serv_doc_type or "1"
        description = inv.l10n_ar_impo_serv_description if doc_type == "3" else ""
        entity_vat = re.sub("[^0-9]", "", inv.l10n_ar_impo_serv_payment_entity_vat or "")
        row = [
            # Campo 1: Tipo de comprobante (1 Factura, 2 Contrato, 3 Otros)
            doc_type,
            # Campo 2: Descripción (solo si tipo = 3)
            (description or "").ljust(20)[:20],
            # Campo 3: Identificación del comprobante
            (inv.l10n_latam_document_number or inv.ref or inv.name or "").ljust(20)[:20],
            # Campo 4: Fecha de la operación
            inv.invoice_date.strftime("%Y%m%d"),
            # Campo 5: Monto en moneda original
            self.format_amount(amount),
            # Campo 6: Código de moneda
            (inv.currency_id.l10n_ar_afip_code or "").ljust(3)[:3],
            # Campo 7: Tipo de cambio (4 enteros 6 decimales)
            self.format_amount(inv.l10n_ar_currency_rate or 1.0, padding=10, decimals=6),
            # Campo 8: CUIT del prestador
            cuit.rjust(11, "0")[:11],
            # Campo 9: NIF del prestador
            nif.ljust(20)[:20],
            # Campo 10: Apellido y nombre / denominación del prestador
            inv.commercial_partner_id.name.ljust(30)[:30],
            # Campo 11: Alícuota aplicable (1050 ó 2100)
            inv.l10n_ar_impo_serv_vat_rate or "2100",
            # Campo 12: Fecha de ingreso del impuesto
            inv.l10n_ar_impo_serv_tax_date.strftime("%Y%m%d"),
            # Campo 13: Monto del impuesto ingresado
            self.format_amount(inv.l10n_ar_impo_serv_tax_amount),
            # Campo 14: Impuesto computable
            self.format_amount(inv.l10n_ar_impo_serv_computable_amount),
            # Campo 15: Identificación del pago / liquidación / constancia
            inv.l10n_ar_impo_serv_payment_ref.ljust(20)[:20],
            # Campo 16: CUIT de la entidad de pago
            entity_vat.rjust(11, "0")[:11],
        ]
        line = "".join(row)
        if len(line) != IMPORT_SERVICES_RECORD_LENGTH:
            raise ValidationError(
                _(
                    "El registro de importación de servicios de %(invoice)s tiene "
                    "%(length)s posiciones en lugar de %(expected)s. Revise los "
                    "importes y el tipo de cambio."
                )
                % {
                    "invoice": inv.display_name,
                    "length": len(line),
                    "expected": IMPORT_SERVICES_RECORD_LENGTH,
                }
            )
        return line

    def compute_import_services_txt(self):
        for rec in self:
            if rec.type != "purchase":
                continue
            invoices, warnings = rec._get_import_services_invoices()
            errors = []
            for inv, _amount in invoices:
                missing = rec._get_import_services_missing_data(inv)
                if missing:
                    errors.append("- %s: %s" % (inv.display_name, "; ".join(missing)))
            if errors:
                raise ValidationError(
                    _(
                        "No se puede generar el TXT de Importaciones de Servicios. "
                        "Faltan datos en estos comprobantes:\n%s"
                    )
                    % "\n".join(errors)
                )
            rec.REGINFO_CV_COMPRAS_IMPO_SERVICIOS = "\r\n".join(
                rec._get_import_services_row(inv, amount) for inv, amount in invoices
            )
            if warnings:
                rec.message_post(
                    body=Markup("%s<br/>%s")
                    % (
                        _("TXT de Importaciones de Servicios:"),
                        Markup("<br/>").join(warnings),
                    )
                )
