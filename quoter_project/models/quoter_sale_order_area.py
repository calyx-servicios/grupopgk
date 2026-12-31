# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, fields, models
from odoo.tools import html_escape
from odoo.exceptions import UserError


class QuoterSaleOrderArea(models.Model):
    _inherit = "quoter.sale.order.area"

    project_service_period = fields.Char(
        string="Servicio / período del proyecto",
        copy=False,
        help="Completa el nombre del proyecto del área: Cliente - Área - Servicio / "
        "período (p. ej. «Auditoría EECC 2026»). Si se deja vacío, se usa el año de "
        "la cotización.",
    )
    project_id = fields.Many2one(
        comodel_name="project.project",
        string="Proyecto",
        readonly=True,
        copy=False,
        help="Proyecto generado para esta área al aceptar la propuesta.",
    )

    def _quoter_project_service_lines(self):
        """Servicios del área que pasan al proyecto (sin secciones ni notas)."""
        self.ensure_one()
        return self.order_line_ids.filtered(
            lambda line: not line.display_type
            and line.product_id
            and not line.quoter_is_area_discount_total_line
        ).sorted(lambda line: (line.sequence, line.id))

    def _quoter_project_default_service_period(self):
        """Sin servicio/período cargado, el proyecto toma el año de la cotización."""
        self.ensure_one()
        return str((self.order_id.date_order or fields.Datetime.now()).year)

    def _quoter_project_name(self):
        """Convención acordada: Cliente - Área - Servicio / período."""
        self.ensure_one()
        period = (
            self.project_service_period or ""
        ).strip() or self._quoter_project_default_service_period()
        return " - ".join(
            part
            for part in (
                self.order_id.partner_id.name,
                self.area_id.name,
                period,
            )
            if part
        )

    def _quoter_check_project_manager(self):
        """El PM del proyecto es el Gerente Responsable del área: tiene que ser un
        usuario interno activo. Si no, se avisa y no se crea ningún proyecto."""
        problems = []
        for block in self:
            manager = block.manager_id
            if not manager:
                problems.append(
                    _("%s: no tiene Gerente Responsable.") % block.area_id.display_name
                )
            elif not manager.active or manager.share:
                problems.append(
                    _("%(area)s: el gerente %(user)s no tiene un usuario activo.")
                    % {"area": block.area_id.display_name, "user": manager.name}
                )
        if problems:
            raise UserError(
                _(
                    "No se pueden crear los proyectos porque el PM de cada proyecto es el "
                    "Gerente Responsable de su área:\n%s\n\nPida a un administrador que "
                    "reactive el usuario del gerente y vuelva a intentarlo."
                )
                % "\n".join("• " + p for p in problems)
            )

    def _quoter_project_values(self):
        self.ensure_one()
        order = self.order_id
        first_line = self._quoter_project_service_lines()[:1]
        values = {
            "name": self._quoter_project_name(),
            "partner_id": order.partner_id.id,
            "company_id": order.company_id.id,
            "sale_line_id": first_line.id,
            "allow_billable": True,
            "allow_timesheets": True,
            "quoter_area_block_id": self.id,
        }
        values.update(self._quoter_project_manager_values())
        return values

    def _quoter_project_manager_values(self):
        """PM del proyecto = Gerente Responsable del área (no quien acepta o creó la
        cotización). Se completan también los campos de PM y Socio de otros módulos de
        la base."""
        self.ensure_one()
        manager = self.manager_id
        Project = self.env["project.project"]
        values = {"user_id": manager.id}
        if "calyx_project_manager_id" in Project._fields:
            values["calyx_project_manager_id"] = manager.id
        if "project_manager" in Project._fields:
            values["project_manager"] = manager.name
        # Socio del proyecto (campo obligatorio en el formulario de proyecto de PGK):
        # el de la venta o, si no lo tiene, el Socio asignado de la propuesta.
        if "partner" in Project._fields:
            order = self.order_id
            socio = ("partner" in order._fields and order.partner) or order.quoter_partner_id
            values["partner"] = socio.id
        return values

    def _quoter_project_task_values(self, project, line):
        self.ensure_one()
        title = (line.name or "").split("\n")[0].strip()
        code = line.product_id.default_code
        if code and title.startswith("[%s]" % code):
            title = title[len(code) + 2 :].strip()
        title = title or line.product_id.name
        detail = "<br/>".join(
            html_escape(text) for text in (line.name or "").splitlines() if text.strip()
        )
        description = _(
            "<p>Servicio vendido en la cotización %(order)s: %(hours)s h.</p><p>%(detail)s</p>"
        ) % {
            "order": html_escape(self.order_id.name),
            "hours": "%d:%02d" % divmod(int(round(line.quoter_total_hours * 60)), 60),
            "detail": detail,
        }
        return {
            "name": title,
            "description": description,
            "project_id": project.id,
            "partner_id": self.order_id.partner_id.id,
            "sale_line_id": line.id,
            "sale_order_id": self.order_id.id,
            "company_id": project.company_id.id,
            # Tarea Padre del servicio: las horas vendidas son el tope bloqueado
            # para planificar sus subtareas.
            "quoter_is_service_parent": True,
            "quoter_sold_hours": line.quoter_total_hours,
            "planned_hours": line.quoter_total_hours,
            "user_ids": [(5, 0, 0)],
            # El equipo valida la planificación antes de cargar horas.
            "quoter_planning_state": "pending",
        }

    def _quoter_create_project(self):
        """Crea el proyecto del área con una Tarea Padre por servicio. No duplica."""
        self.ensure_one()
        if self.project_id:
            return self.project_id
        self._quoter_check_project_manager()
        lines = self._quoter_project_service_lines()
        if not lines:
            return self.env["project.project"]
        company = self.order_id.company_id
        Project = (
            self.env["project.project"]
            .sudo()
            .with_company(company)
            .with_context(calyx_sale_project_generation=True, mail_create_nosubscribe=True)
        )
        project = Project.create(self._quoter_project_values())
        Task = (
            self.env["project.task"]
            .sudo()
            .with_company(company)
            .with_context(mail_create_nosubscribe=True, quoter_project_generation=True)
        )
        for line in lines:
            task = Task.create(self._quoter_project_task_values(project, line))
            # Vincula la línea con su proyecto y tarea: así la OV muestra sus proyectos.
            line.sudo().with_context(quoter_confirm_bypass_workflow_lock=True).write(
                {"project_id": project.id, "task_id": task.id}
            )
        self.sudo().with_context(quoter_workflow_transition=True).write(
            {"project_id": project.id}
        )
        return project
