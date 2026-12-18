# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Un proyecto por área al aceptar la propuesta del cotizador."""

from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import QuoterProjectCommon


@tagged("post_install", "-at_install")
class TestQuoterAreaProjects(QuoterProjectCommon):
    def test_two_areas_two_projects(self):
        order = self._quotation(
            {"Impuestos": self.products["Impuestos"], "Liquidaciones": self.products["Liquidaciones"][:1]}
        )
        order = self._accept(order)
        self.assertEqual(order.state, "sale")
        self.assertEqual(order.quoter_workflow_state, "aprobado_cliente")
        projects = self._projects(order)
        self.assertEqual(len(projects), 2)
        by_area = {p.quoter_area_id.name: p for p in projects}
        self.assertEqual(self._services(by_area["Impuestos"]), self.products["Impuestos"])
        self.assertEqual(
            self._services(by_area["Liquidaciones"]), self.products["Liquidaciones"][:1]
        )
        for project in projects:
            self.assertEqual(project.sale_order_id, order)
            self.assertEqual(project.partner_id, self.partner)
            self.assertEqual(project.company_id, order.company_id)
        # El botón «Proyectos» estándar de la OV muestra los proyectos de las áreas.
        self.assertEqual(order.project_ids, projects)
        action = order.action_view_project_ids()
        self.assertEqual(
            self.env["project.project"].search(action["domain"]), projects
        )
        # El kanban de proyectos que abre ese botón lee las horas planificadas.
        projects.with_user(self.gerente).read(["has_planned_hours_tasks", "remaining_hours"])

    def test_one_area_one_project(self):
        order = self._accept(self._quotation({"Impuestos": self.products["Impuestos"]}))
        self.assertEqual(len(self._projects(order)), 1)
        self.assertEqual(len(self._projects(order).task_ids), 2)

    def test_project_name_convention(self):
        order = self._quotation(
            {"Impuestos": self.products["Impuestos"], "Liquidaciones": self.products["Liquidaciones"]}
        )
        block = order.quoter_area_block_ids.filtered(lambda b: b.area_id.name == "Impuestos")
        block.with_user(self.gerente).write({"project_service_period": "Compliance 2027"})
        order = self._accept(order)
        year = order.date_order.year
        names = sorted(self._projects(order).mapped("name"))
        self.assertEqual(
            names,
            sorted(
                [
                    "Cliente proyectos por área - Impuestos - Compliance 2027",
                    "Cliente proyectos por área - Liquidaciones - %s" % year,
                ]
            ),
        )

    def test_task_per_service_without_code(self):
        order = self._accept(self._quotation({"Impuestos": self.products["Impuestos"][:1]}))
        task = self._projects(order).task_ids
        self.assertEqual(task.name, "Impuestos servicio 1")
        self.assertEqual(task.sale_order_id, order)
        self.assertFalse(task.user_ids)

    def test_projects_not_duplicated(self):
        order = self._accept(self._quotation({"Impuestos": self.products["Impuestos"]}))
        before = self._projects(order)
        order._quoter_create_area_projects()
        self.assertEqual(self._projects(order), before)

    def test_manual_confirm_blocked(self):
        order = self._quotation({"Impuestos": self.products["Impuestos"]})
        with self.assertRaises(UserError):
            order.with_user(self.gerente).action_confirm()
        self.assertEqual(order.state, "draft")

    def test_confirm_buttons_hidden_for_quotations(self):
        arch = self.env["sale.order"].fields_view_get(
            self.env.ref("sale.view_order_form").id, "form"
        )["arch"]
        buttons = etree.fromstring(arch).xpath("//button[@name='action_confirm']")
        self.assertTrue(buttons)
        for button in buttons:
            self.assertIn("is_quotation", button.get("modifiers"))

    def _set_manager(self, order, area_code, user):
        block = order.quoter_area_block_ids.filtered(lambda b: b.area_id.name == area_code)
        block.sudo().with_context(quoter_workflow_transition=True).write({"manager_id": user.id})

    def test_pm_is_area_manager(self):
        order = self._quotation(
            {"Impuestos": self.products["Impuestos"], "Liquidaciones": self.products["Liquidaciones"]}
        )
        self._set_manager(order, "Liquidaciones", self.gerente_liq)
        order = self._accept(order)
        by_area = {p.quoter_area_id.name: p for p in self._projects(order)}
        # Cada proyecto con el gerente de su área, no con quien creó la cotización.
        self.assertEqual(by_area["Impuestos"].user_id, self.gerente)
        self.assertEqual(by_area["Liquidaciones"].user_id, self.gerente_liq)
        self.assertNotEqual(by_area["Liquidaciones"].user_id, order.create_uid)
        project = by_area["Liquidaciones"]
        if "calyx_project_manager_id" in project._fields:
            self.assertEqual(project.calyx_project_manager_id, self.gerente_liq)
        if "project_manager" in project._fields:
            self.assertEqual(project.project_manager, self.gerente_liq.name)
        # El Socio del proyecto es el de la propuesta.
        if "partner" in project._fields:
            self.assertEqual(project.partner, self.socio)

    def test_inactive_manager_blocks_acceptance(self):
        order = self._quotation(
            {"Impuestos": self.products["Impuestos"], "Liquidaciones": self.products["Liquidaciones"]}
        )
        self._set_manager(order, "Liquidaciones", self.gerente_liq)
        order.sudo().with_context(quoter_workflow_transition=True).write(
            {"quoter_workflow_state": "enviado_cliente"}
        )
        self.gerente_liq.active = False
        with self.assertRaisesRegex(UserError, "Liquidaciones"):
            order.with_user(self.contratos).action_quoter_client_approved()
        self.assertEqual(order.quoter_workflow_state, "enviado_cliente")
        self.assertEqual(order.state, "draft")
        self.assertFalse(self._projects(order))

    def test_missing_manager_blocks_project(self):
        order = self._quotation({"Impuestos": self.products["Impuestos"]})
        block = order.quoter_area_block_ids
        # El cotizador no deja vaciar el gerente; puede pasar con datos anteriores.
        self.env.cr.execute(
            "UPDATE quoter_sale_order_area SET manager_id = NULL WHERE id = %s", (block.id,)
        )
        block.invalidate_cache()
        with self.assertRaisesRegex(UserError, "Gerente Responsable"):
            order.sudo()._quoter_create_area_projects()
        self.assertFalse(block.project_id)
