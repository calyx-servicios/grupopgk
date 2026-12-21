import re
from collections import defaultdict

from markupsafe import Markup

from odoo import _, api, models
from odoo.exceptions import ValidationError

# Tipos de comprobante del Libro IVA Digital con los que se informan los
# comprobantes del exterior sin código AFIP (FA-I / NC-I).
FOREIGN_INVOICE_CODE = 41  # Otros comprobantes C que cumplan con la R.G. 1415
FOREIGN_REFUND_CODE = 38  # Notas de crédito o documento equivalente R.G. 1415
FOREIGN_POINT_OF_SALE = 1
# Sin IVA: el comprobante no discrimina alícuotas y la operación es no alcanzada.
FOREIGN_OPERATION_CODE = "A"


class AccountVatLedger(models.Model):
    _inherit = "account.vat.ledger"

    # ------------------------------------------------------------------
    # Selección de comprobantes
    # ------------------------------------------------------------------

    def _get_foreign_txt_invoices(self):
        """Comprobantes del exterior sin código AFIP (FA-I / NC-I) del período.

        Los TXT de l10n_ar_reports los excluyen porque su tipo de documento no
        tiene código. Se agregan al TXT de comprobantes como comprobantes C:
        sin registros en el TXT de alícuotas.
        """
        self.ensure_one()
        if self.type != "purchase":
            return self.env["account.move"]
        return self.env["account.move"].search(
            [
                ("id", "in", self.invoice_ids.mapped("move_id").ids),
                ("l10n_ar_is_import_service", "=", True),
                ("state", "=", "posted"),
            ],
            order="invoice_date asc, name asc, id asc",
        )

    # ------------------------------------------------------------------
    # Datos del registro
    # ------------------------------------------------------------------

    @api.model
    def _get_foreign_partner_vat(self, partner):
        """CUIT del vendedor del exterior (11 dígitos, o vacío si no se puede armar).

        Si el proveedor está identificado con CUIT se usa ese número. Si no, el
        CUIT genérico de su país (persona jurídica o física según "Es una empresa").
        """
        partner = partner.commercial_partner_id
        if partner.l10n_latam_identification_type_id.l10n_ar_afip_code == "80":
            cuit = partner.vat or ""
        else:
            country = partner.country_id
            cuit = (
                country.l10n_ar_legal_entity_vat
                if partner.is_company
                else country.l10n_ar_natural_vat
            ) or ""
        cuit = re.sub("[^0-9]", "", cuit)
        return cuit if len(cuit) == 11 else ""

    @api.model
    def _get_foreign_document_code(self, inv):
        return FOREIGN_REFUND_CODE if inv.move_type == "in_refund" else FOREIGN_INVOICE_CODE

    @api.model
    def _get_foreign_invoice_number(self, inv):
        """Número numérico a partir del número del proveedor.

        Se toman solo los dígitos ("IN-003-740-724" -> 3740724). Si no tiene
        dígitos se usa el ID interno del asiento. Máximo 20 dígitos.
        """
        digits = re.sub("[^0-9]", "", inv.l10n_latam_document_number or "")
        number = int(digits[-20:]) if digits and int(digits[-20:]) else inv.id
        return "{:0>20d}".format(number)

    def _get_foreign_missing_data(self, inv):
        missing = []
        if not self._get_foreign_partner_vat(inv.partner_id):
            missing.append(
                _("CUIT del vendedor (identificar con CUIT o cargar el país del proveedor)")
            )
        if not inv.currency_id.l10n_ar_afip_code:
            missing.append(_("código AFIP de la moneda %s") % inv.currency_id.name)
        return missing

    def _get_foreign_cbte_row(self, inv):
        """Registro de LIBRO_IVA_DIGITAL_COMPRAS_CBTE para un comprobante del
        exterior: comprobante C, sin alícuotas y con operación no alcanzada.
        Los importes siguen el mismo criterio que l10n_ar_reports_purchase_fx:
        en moneda original si el comprobante es en moneda extranjera."""
        self.ensure_one()
        company_currency = inv.currency_id == inv.company_id.currency_id
        amounts = inv._l10n_ar_get_amounts(company_currency=company_currency)
        amount_total = (
            abs(inv.amount_total_signed) if company_currency else inv.amount_total
        )
        row = [
            # Campo 1: Fecha de comprobante
            inv.invoice_date.strftime("%Y%m%d"),
            # Campo 2: Tipo de comprobante
            "{:0>3d}".format(self._get_foreign_document_code(inv)),
            # Campo 3: Punto de venta
            "{:0>5d}".format(FOREIGN_POINT_OF_SALE),
            # Campo 4: Número de comprobante
            self._get_foreign_invoice_number(inv),
            # Campo 5: Despacho de importación
            "".rjust(16, " "),
            # Campo 6: Código de documento del vendedor (CUIT)
            "80",
            # Campo 7: Número de identificación del vendedor (CUIT país)
            self._get_foreign_partner_vat(inv.partner_id).rjust(20, "0"),
            # Campo 8: Apellido y nombre o denominación del vendedor
            inv.commercial_partner_id.name.ljust(30, " ")[:30],
            # Campo 9: Importe total de la operación
            self.format_amount(amount_total),
            # Campo 10: Conceptos que no integran el precio neto gravado
            # (comprobante C: no se discrimina)
            self.format_amount(0),
            # Campo 11: Operaciones exentas (comprobante C: no se discrimina)
            self.format_amount(0),
            # Campo 12: Percepciones o pagos a cuenta de IVA
            self.format_amount(amounts["vat_perc_amount"]),
            # Campo 13: Percepciones o pagos a cuenta de otros impuestos nacionales
            self.format_amount(amounts["profits_perc_amount"] + amounts["other_perc_amount"]),
            # Campo 14: Percepciones de ingresos brutos
            self.format_amount(amounts["iibb_perc_amount"]),
            # Campo 15: Percepciones de impuestos municipales
            self.format_amount(amounts["mun_perc_amount"]),
            # Campo 16: Impuestos internos
            self.format_amount(amounts["intern_tax_amount"]),
            # Campo 17: Código de moneda
            str(inv.currency_id.l10n_ar_afip_code),
            # Campo 18: Tipo de cambio
            self.format_amount(inv.l10n_ar_currency_rate or 1.0, padding=10, decimals=6),
            # Campo 19: Cantidad de alícuotas (comprobante C: 0)
            "0",
            # Campo 20: Código de operación
            FOREIGN_OPERATION_CODE,
            # Campo 21: Crédito fiscal computable
            self.format_amount(0),
            # Campo 22: Otros tributos
            self.format_amount(amounts["other_taxes_amount"]),
            # Campo 23: CUIT emisor / corredor
            self.format_amount(0, padding=11),
            # Campo 24: Denominación emisor / corredor
            "".ljust(30, " "),
            # Campo 25: IVA comisión
            self.format_amount(0),
        ]
        return "".join(row)

    # ------------------------------------------------------------------
    # TXT de comprobantes
    # ------------------------------------------------------------------

    def _check_foreign_txt_invoices(self, invoices):
        errors = []
        for inv in invoices:
            missing = self._get_foreign_missing_data(inv)
            if missing:
                errors.append("- %s: %s" % (inv.display_name, "; ".join(missing)))
        if errors:
            raise ValidationError(
                _(
                    "No se pueden generar los TXT. Faltan datos en estos "
                    "comprobantes del exterior:\n%s"
                )
                % "\n".join(errors)
            )

    def _get_foreign_duplicate_warnings(self, invoices):
        """Comprobantes del exterior que comparten tipo, número y CUIT: el
        aplicativo de ARCA los toma como el mismo comprobante."""
        groups = defaultdict(list)
        for inv in invoices:
            key = (
                self._get_foreign_document_code(inv),
                self._get_foreign_invoice_number(inv),
                self._get_foreign_partner_vat(inv.partner_id),
            )
            groups[key].append(inv)
        return [
            _("Mismo tipo, número y CUIT del vendedor: %s") % ", ".join(i.display_name for i in invs)
            for invs in groups.values()
            if len(invs) > 1
        ]

    def _get_REGINFO_CV_CBTE(self, alicuotas):
        invoices = self._get_foreign_txt_invoices()
        self._check_foreign_txt_invoices(invoices)
        res = super()._get_REGINFO_CV_CBTE(alicuotas)
        if invoices:
            lines = [self.REGINFO_CV_CBTE] if self.REGINFO_CV_CBTE else []
            lines += [self._get_foreign_cbte_row(inv) for inv in invoices]
            self.REGINFO_CV_CBTE = "\r\n".join(lines)
            warnings = self._get_foreign_duplicate_warnings(invoices)
            if warnings:
                self.message_post(
                    body=Markup("%s<br/>%s")
                    % (
                        _("TXT de comprobantes, comprobantes del exterior:"),
                        Markup("<br/>").join(warnings),
                    )
                )
        return res
