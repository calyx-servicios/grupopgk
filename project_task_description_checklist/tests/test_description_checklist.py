from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestDescriptionChecklist(TransactionCase):
    """Check the mandatory description and the Testing OK checklist gate."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project = cls.env["project.project"].create({
            "name": "Description checklist project",
        })

    def _create_task(self, name, **values):
        defaults = {
            "name": name,
            "project_id": self.project.id,
            "description": "<p>Contexto y desarrollo</p>",
        }
        defaults.update(values)
        return self.env["project.task"].create(defaults)

    def _create_sale_line(self):
        # Reuse an existing partner: client databases add identity checks.
        partner = self.env.company.partner_id
        product = self.env["product.product"].create({
            "name": "Checklist service",
            "type": "service",
        })
        order_values = {
            "partner_id": partner.id,
            "order_line": [(0, 0, {
                "product_id": product.id,
                "product_uom_qty": 1.0,
            })],
        }
        # Required by client sale customizations when they are installed.
        if "date_of_issue" in self.env["sale.order"]._fields:
            order_values["date_of_issue"] = fields.Datetime.now()
        order = self.env["sale.order"].create(order_values)
        return order.order_line

    def test_description_cannot_be_emptied_on_plain_task(self):
        task = self._create_task("Plain task")
        with self.assertRaises(ValidationError):
            task.description = "<p><br></p>"

    def test_inherited_sale_line_does_not_exempt_manual_tasks(self):
        """Only the task the sale line generated may have no description."""
        if "sale_line_id" not in self.env["project.task"]._fields:
            self.skipTest("sale_timesheet is not installed")
        sale_line = self._create_sale_line()
        manual = self._create_task("Manual task")
        generated = self._create_task("Generated task")
        (manual | generated).write({"sale_line_id": sale_line.id})
        sale_line.task_id = generated

        with self.assertRaises(ValidationError):
            manual.description = False
        generated.description = False
        self.assertFalse(generated.description)

    def test_description_change_is_logged_in_chatter(self):
        task = self._create_task("Tracked task")
        task.description = "<p>Nueva versión</p>"
        self.assertIn(
            "Descripción modificada",
            task.message_ids[0].body,
        )

    def test_renamed_canonical_testing_ok_stage_still_requires_checklist(self):
        stage = self.env.ref(
            "project_task_type_workflow.stage_testing_ok",
            raise_if_not_found=False,
        )
        if not stage:
            self.skipTest("project_task_type_workflow is not installed")
        stage.name = "QA aprobada"
        task = self._create_task("Checklist task")
        with self.assertRaises(UserError):
            task._check_stage_change_requires_checklist({"stage_id": stage.id})
        task.acceptance_criteria_ids = [(0, 0, {
            "name": "Funciona",
            "is_validated": True,
        })]
        task._check_stage_change_requires_checklist({"stage_id": stage.id})
