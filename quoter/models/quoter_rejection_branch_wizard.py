# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class QuoterRejectionBranchWizard(models.TransientModel):
    """Decide qué pasa con una propuesta Rechazada por el cliente."""

    _name = "quoter.rejection.branch.wizard"
    _description = "Rama del rechazo de cotización"

    order_id = fields.Many2one(
        comodel_name="sale.order",
        string="Cotización",
        required=True,
        readonly=True,
        ondelete="cascade",
    )
    branch = fields.Selection(
        selection=[
            ("archive", "Archivar"),
            ("preparation", "Volver a En Elaboración"),
            ("approval", "Volver a En Aprobación"),
        ],
        string="Rama",
        required=True,
        readonly=True,
    )
    branch_help = fields.Char(compute="_compute_branch_help")
    rejection_reason = fields.Text(
        string="Motivo del rechazo",
        required=True,
        help="Obligatorio para ejecutar cualquier rama. Se propone el motivo cargado al "
        "registrar el rechazo del cliente; puede completarse o corregirse.",
    )

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        order_id = res.get("order_id") or self.env.context.get("default_order_id")
        if "rejection_reason" in fields_list and order_id and not res.get("rejection_reason"):
            order = self.env["sale.order"].browse(order_id)
            res["rejection_reason"] = order.quoter_rejection_reason or False
        return res

    @api.depends("branch")
    def _compute_branch_help(self):
        texts = {
            "archive": _(
                "La propuesta se cierra: deja de verse en el listado de cotizaciones "
                "activas, pero se puede consultar con el filtro Archivadas."
            ),
            "preparation": _(
                "La cotización vuelve a En Elaboración para que el gerente la ajuste."
            ),
            "approval": _(
                "La cotización vuelve directo a En Aprobación, para que el Socio ajuste "
                "el precio (descuento / recargo)."
            ),
        }
        for wizard in self:
            wizard.branch_help = texts.get(wizard.branch) or False

    def action_confirm(self):
        self.ensure_one()
        if not (self.rejection_reason or "").strip():
            raise UserError(_("Indique el motivo del rechazo para continuar."))
        self.order_id._quoter_apply_rejection_branch(self.branch, self.rejection_reason)
        return {"type": "ir.actions.act_window_close"}
