# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from markupsafe import Markup

from odoo import _, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _quoter_before_client_acceptance(self):
        super()._quoter_before_client_acceptance()
        self.sudo()._quoter_project_blocks()._quoter_check_project_manager()

    def _quoter_project_blocks(self):
        """Áreas que generan proyecto: no canceladas, sin proyecto y con servicios."""
        self.ensure_one()
        return self.quoter_area_block_ids.filtered(
            lambda b: b.state != "cancel"
            and not b.project_id
            and b._quoter_project_service_lines()
        ).sorted(lambda b: (b.sequence, b.id))

    def _quoter_after_client_acceptance(self):
        super()._quoter_after_client_acceptance()
        self._quoter_create_area_projects()

    def _quoter_create_area_projects(self):
        """Un proyecto por área de la cotización, con solo los servicios de esa área."""
        self.ensure_one()
        created = self.env["project.project"]
        # Quien acepta (Contratos) puede no ver las áreas por las reglas de acceso del
        # cotizador; la generación de proyectos abarca todas las áreas de la propuesta.
        blocks = self.sudo()._quoter_project_blocks()
        blocks._quoter_check_project_manager()
        for block in blocks:
            created |= block._quoter_create_project()
        if created:
            items = Markup("").join(
                Markup("<li>%s (PM: %s)</li>") % (project.name, project.user_id.name)
                for project in created
            )
            self._quoter_message_post(
                Markup("<b>%s</b><ul>%s</ul>") % (_("Proyectos generados por área"), items)
            )
        return created
