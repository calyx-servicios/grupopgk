# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError


class QuoterRejectionWizard(models.TransientModel):
    _name = "quoter.rejection.wizard"
    _description = "Rechazo de cotización con comentarios"

    order_id = fields.Many2one(
        comodel_name="sale.order",
        string="Cotización",
        required=True,
        readonly=True,
        ondelete="cascade",
    )
    reject_mode = fields.Selection(
        selection=[
            ("internal", "Devolución a elaboración (Socio aprobador)"),
            ("client", "Rechazo del cliente (Contratos)"),
        ],
        string="Tipo de rechazo",
        required=True,
        readonly=True,
    )
    rejection_reason = fields.Text(
        string="Comentarios",
        required=True,
        help="Motivo. Si el socio devuelve, la cotización vuelve a En Elaboración; si el "
        "cliente rechaza, queda en Rechazada.",
    )

    def action_confirm(self):
        self.ensure_one()
        order = self.order_id
        reason = (self.rejection_reason or "").strip()
        if not reason:
            raise UserError(_("Debe indicar comentarios de rechazo."))
        if self.reject_mode == "internal":
            if order.quoter_workflow_state != "en_aprobacion":
                raise UserError(_("La cotización ya no está En Aprobación."))
            order._quoter_check_assigned_approver()
            order._quoter_workflow_transition(
                "en_preparacion",
                rejection_reason=reason,
                chatter_body=_("Devuelta a elaboración por el socio aprobador."),
            )
        else:
            if order.quoter_workflow_state != "enviado_cliente":
                raise UserError(_("La cotización no está en estado Enviada al Cliente."))
            if not order._quoter_user_is_contratos_profile():
                raise AccessError(
                    _("Solo el perfil Contratos puede registrar la respuesta del cliente.")
                )
            order._quoter_workflow_transition(
                "rechazado_cliente",
                rejection_reason=reason,
                chatter_body=_("Respuesta del cliente registrada: Rechazada."),
            )
        return {"type": "ir.actions.act_window_close"}
