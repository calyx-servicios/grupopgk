from unittest import SkipTest

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestImportServicesTxt(TransactionCase):
    """Usa una compañía argentina Responsable Inscripto existente en la base.

    No se crean compañías nuevas (como en l10n_ar.tests.common.TestAr) porque en
    las bases del proyecto hay addons que intervienen en la creación de
    compañías, partners y proyectos. Las fechas están en un período sin
    comprobantes reales para que el ledger solo vea los del test.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.journal = cls.env["account.journal"].search(
            [
                ("type", "=", "purchase"),
                ("l10n_latam_use_documents", "=", True),
                ("company_id.partner_id.l10n_ar_afip_responsibility_type_id.code", "=", "1"),
            ],
            limit=1,
        )
        if not cls.journal:
            raise SkipTest("No hay una compañía AR Responsable Inscripto con diario de compras")
        cls.company = cls.journal.company_id
        cls.env.user.write(
            {
                "company_ids": [(4, cls.company.id)],
                "company_id": cls.company.id,
            }
        )
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=[cls.company.id]))
        cls.tax_no_corresponde = cls.env["account.tax"].search(
            [
                ("company_id", "=", cls.company.id),
                ("type_tax_use", "=", "purchase"),
                ("tax_group_id", "=", cls.env.ref("l10n_ar.tax_group_iva_no_corresponde").id),
            ],
            limit=1,
        )
        if not cls.tax_no_corresponde:
            raise SkipTest("La compañía no tiene el impuesto de compras 'IVA No Corresponde'")
        cls.partner_ext = cls.env["res.partner"].create(
            {
                "name": "Proveedor Exterior Test CU2165",
                "is_company": True,
                "country_id": cls.env.ref("base.es").id,
                "l10n_latam_identification_type_id": cls.env.ref("l10n_latam_base.it_fid").id,
                "vat": "ESB12345678",
                "l10n_ar_afip_responsibility_type_id": cls.env.ref("l10n_ar.res_EXT").id,
            }
        )
        # algunas cuentas de gasto exigen cuenta analítica (account_ux)
        cls.analytic_account = cls.env["account.analytic.account"].search(
            [("company_id", "in", [cls.company.id, False])], limit=1
        )
        cls.doc_fa_ext = cls.env.ref("l10n_ar.fa_exterior")
        cls.doc_nc_ext = cls.env.ref("l10n_ar.nc_exterior")
        cls.date = fields.Date.from_string("2030-01-10")

    def _create_ext_bill(self, number, amount, move_type="in_invoice", doc_type=None, reversed_entry=None):
        move = self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": self.partner_ext.id,
                "journal_id": self.journal.id,
                "invoice_date": self.date,
                "date": self.date,
                "currency_id": self.company.currency_id.id,
                "l10n_latam_document_type_id": (doc_type or self.doc_fa_ext).id,
                "l10n_latam_document_number": number,
                "reversed_entry_id": reversed_entry and reversed_entry.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Servicio del exterior",
                            "quantity": 1,
                            "price_unit": amount,
                            "tax_ids": [(6, 0, self.tax_no_corresponde.ids)],
                            "analytic_account_id": self.analytic_account.id,
                        },
                    )
                ],
            }
        )
        move.action_post()
        return move

    def _fill_payment_data(self, move, tax_amount=210.0):
        move.write(
            {
                "l10n_ar_impo_serv_tax_date": "2030-01-20",
                "l10n_ar_impo_serv_tax_amount": tax_amount,
                "l10n_ar_impo_serv_payment_ref": "VEP123456",
                "l10n_ar_impo_serv_payment_entity_vat": "30-50001091-2",
            }
        )

    def _create_ledger(self):
        return self.env["account.vat.ledger"].create(
            {
                "company_id": self.company.id,
                "type": "purchase",
                "date_from": "2030-01-01",
                "date_to": "2030-01-31",
                "journal_ids": [(6, 0, self.journal.ids)],
                "first_page": 1,
            }
        )

    def _lines(self, ledger):
        return (ledger.REGINFO_CV_COMPRAS_IMPO_SERVICIOS or "").split("\r\n")

    def test_01_flag_import_service(self):
        bill = self._create_ext_bill("INV-0001", 1000.0)
        self.assertTrue(bill.l10n_ar_is_import_service)
        self.assertEqual(bill.l10n_ar_impo_serv_vat_rate, "2100")
        self.assertEqual(bill.l10n_ar_impo_serv_doc_type, "1")

    def test_02_record_layout(self):
        bill = self._create_ext_bill("INV-0001", 1000.0)
        self._fill_payment_data(bill)
        self.assertEqual(bill.l10n_ar_impo_serv_computable_amount, 210.0)
        ledger = self._create_ledger()
        ledger.compute_import_services_txt()
        lines = self._lines(ledger)
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual(len(line), 211)
        expected = {
            (1, 1): "1",
            (2, 21): " " * 20,
            (22, 41): bill.l10n_latam_document_number.ljust(20),
            (42, 49): "20300110",
            (50, 64): "000000000100000",
            (65, 67): self.company.currency_id.l10n_ar_afip_code,
            (68, 77): "0001000000",
            (78, 88): self.env.ref("base.es").l10n_ar_legal_entity_vat,
            (89, 108): "ESB12345678".ljust(20),
            (109, 138): "Proveedor Exterior Test CU2165",
            (139, 142): "2100",
            (143, 150): "20300120",
            (151, 165): "000000000021000",
            (166, 180): "000000000021000",
            (181, 200): "VEP123456".ljust(20),
            (201, 211): "30500010912",
        }
        for (start, end), value in expected.items():
            self.assertEqual(line[start - 1:end], value, "Posiciones %s-%s" % (start, end))
        self.assertTrue(ledger.import_services_file)

    def test_03_full_reversal_excluded(self):
        bill = self._create_ext_bill("INV-0002", 500.0)
        self._create_ext_bill(
            "NC-0002", 500.0, move_type="in_refund", doc_type=self.doc_nc_ext, reversed_entry=bill
        )
        ledger = self._create_ledger()
        # sin datos de pago no falla: la factura revertida no se informa
        ledger.compute_import_services_txt()
        self.assertFalse(ledger.REGINFO_CV_COMPRAS_IMPO_SERVICIOS)

    def test_04_partial_reversal_net(self):
        bill = self._create_ext_bill("INV-0003", 500.0)
        self._create_ext_bill(
            "NC-0003", 200.0, move_type="in_refund", doc_type=self.doc_nc_ext, reversed_entry=bill
        )
        self._fill_payment_data(bill, tax_amount=63.0)
        ledger = self._create_ledger()
        ledger.compute_import_services_txt()
        lines = self._lines(ledger)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0][49:64], "000000000030000")
        self.assertIn("INV-0003", ledger.message_ids[0].body)

    def test_05_missing_data(self):
        self._create_ext_bill("INV-0004", 100.0)
        ledger = self._create_ledger()
        with self.assertRaisesRegex(ValidationError, "fecha de ingreso del impuesto"):
            ledger.compute_import_services_txt()

    def test_06_regular_txt_unchanged(self):
        bill = self._create_ext_bill("INV-0005", 100.0)
        self._fill_payment_data(bill)
        ledger = self._create_ledger()
        ledger.compute_txt_data()
        cbte, alicuotas = ledger.REGINFO_CV_CBTE, ledger.REGINFO_CV_ALICUOTAS
        self.assertFalse(cbte)
        ledger.compute_import_services_txt()
        self.assertEqual(ledger.REGINFO_CV_CBTE, cbte)
        self.assertEqual(ledger.REGINFO_CV_ALICUOTAS, alicuotas)
        self.assertTrue(ledger.REGINFO_CV_COMPRAS_IMPO_SERVICIOS)
