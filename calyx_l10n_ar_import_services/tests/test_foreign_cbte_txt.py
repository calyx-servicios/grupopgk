from unittest import SkipTest

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged

CBTE_RECORD_LENGTH = 325


@tagged("post_install", "-at_install")
class TestForeignCbteTxt(TransactionCase):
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
                "name": "Proveedor Exterior Test",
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

    def _create_ext_bill(self, number, amount, move_type="in_invoice", doc_type=None, partner=None):
        move = self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": (partner or self.partner_ext).id,
                "journal_id": self.journal.id,
                "invoice_date": self.date,
                "date": self.date,
                "currency_id": self.company.currency_id.id,
                "l10n_latam_document_type_id": (doc_type or self.doc_fa_ext).id,
                "l10n_latam_document_number": number,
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

    def _cbte_lines(self, ledger):
        return [line for line in (ledger.REGINFO_CV_CBTE or "").split("\r\n") if line]

    def test_01_flag_foreign_document(self):
        bill = self._create_ext_bill("INV-0001", 1000.0)
        refund = self._create_ext_bill(
            "CN-0001", 100.0, move_type="in_refund", doc_type=self.doc_nc_ext
        )
        self.assertTrue(bill.l10n_ar_is_import_service)
        self.assertTrue(refund.l10n_ar_is_import_service)

    def test_02_invoice_record_layout(self):
        bill = self._create_ext_bill("IN-003-740-724", 1000.0)
        ledger = self._create_ledger()
        ledger.compute_txt_data()
        lines = self._cbte_lines(ledger)
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual(len(line), CBTE_RECORD_LENGTH)
        expected = {
            (1, 8): "20300110",
            (9, 11): "041",
            (12, 16): "00001",
            (17, 36): "3740724".rjust(20, "0"),
            (37, 52): " " * 16,
            (53, 54): "80",
            (55, 74): self.env.ref("base.es").l10n_ar_legal_entity_vat.rjust(20, "0"),
            (75, 104): "Proveedor Exterior Test".ljust(30),
            (105, 119): "000000000100000",
            (120, 134): "0" * 15,
            (135, 149): "0" * 15,
            (225, 227): self.company.currency_id.l10n_ar_afip_code,
            (228, 237): "0001000000",
            (238, 238): "0",
            (239, 239): "A",
            (240, 254): "0" * 15,
            (270, 280): "0" * 11,
            (281, 310): " " * 30,
        }
        for (start, end), value in expected.items():
            self.assertEqual(line[start - 1:end], value, "Posiciones %s-%s" % (start, end))
        # comprobante C: no lleva registros de alícuotas
        self.assertFalse(ledger.REGINFO_CV_ALICUOTAS)
        self.assertTrue(bill.l10n_ar_is_import_service)

    def test_03_refund_record(self):
        self._create_ext_bill("CN-0002", 200.0, move_type="in_refund", doc_type=self.doc_nc_ext)
        ledger = self._create_ledger()
        ledger.compute_txt_data()
        lines = self._cbte_lines(ledger)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0][8:11], "038")
        self.assertEqual(lines[0][104:119], "000000000020000")
        self.assertEqual(lines[0][237:239], "0A")

    def test_04_partner_identified_with_cuit(self):
        partner = self.partner_ext.copy(
            {
                "name": "Proveedor Exterior con CUIT",
                "l10n_latam_identification_type_id": self.env.ref("l10n_ar.it_cuit").id,
                "vat": "55000002126",
                "country_id": False,
            }
        )
        self._create_ext_bill("123", 10.0, partner=partner)
        ledger = self._create_ledger()
        ledger.compute_txt_data()
        self.assertEqual(self._cbte_lines(ledger)[0][54:74], "55000002126".rjust(20, "0"))

    def test_05_missing_partner_country(self):
        partner = self.partner_ext.copy(
            {"name": "Proveedor sin país", "country_id": False, "vat": "ESB12345678"}
        )
        self._create_ext_bill("INV-0005", 100.0, partner=partner)
        ledger = self._create_ledger()
        with self.assertRaisesRegex(ValidationError, "CUIT del vendedor"):
            ledger.compute_txt_data()

    def test_06_number_without_digits_and_duplicates(self):
        bill = self._create_ext_bill("ABC-XYZ", 10.0)
        self._create_ext_bill("INV-12", 10.0)
        self._create_ext_bill("IN-0-12", 20.0)
        ledger = self._create_ledger()
        ledger.compute_txt_data()
        numbers = [line[16:36] for line in self._cbte_lines(ledger)]
        self.assertIn("{:0>20d}".format(bill.id), numbers)
        self.assertEqual(numbers.count("12".rjust(20, "0")), 2)
        self.assertIn("Mismo tipo, número y CUIT", ledger.message_ids[0].body)

    def test_07_draft_excluded(self):
        bill = self._create_ext_bill("INV-0007", 10.0)
        bill.button_draft()
        ledger = self._create_ledger()
        ledger.compute_txt_data()
        self.assertFalse(self._cbte_lines(ledger))
