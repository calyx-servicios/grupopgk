# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)
"""Seguimiento de propuestas enviadas al cliente que no tienen respuesta."""

from datetime import timedelta

from odoo import _, api, fields, models

QUOTER_UNANSWERED_DAYS_PARAM = "quoter.unanswered_proposal_days"
QUOTER_UNANSWERED_DAYS_DEFAULT = 30
QUOTER_UNANSWERED_ACTIVITY_TYPE = "quoter.mail_activity_type_quoter_unanswered"


class SaleOrder(models.Model):
    _inherit = "sale.order"

    quoter_sent_to_client_date = fields.Datetime(
        string="Enviada al cliente el",
        readonly=True,
        copy=False,
        index=True,
        help="Fecha y hora en que la propuesta pasó a Enviada al Cliente.",
    )
    quoter_sent_to_client_user_id = fields.Many2one(
        comodel_name="res.users",
        string="Enviada por",
        readonly=True,
        copy=False,
        help="Usuario de Contratos que envió la propuesta al cliente. Recibe la "
        "actividad de seguimiento cuando la propuesta queda sin respuesta.",
    )
    quoter_unanswered_alert_date = fields.Datetime(
        string="Última alerta sin respuesta",
        readonly=True,
        copy=False,
    )
    quoter_days_in_sent_state = fields.Integer(
        string="Días sin respuesta",
        compute="_compute_quoter_unanswered",
        help="Días que la propuesta lleva en Enviada al Cliente.",
    )
    quoter_unanswered_overdue = fields.Boolean(
        string="Plazo de respuesta vencido",
        compute="_compute_quoter_unanswered",
        search="_search_quoter_unanswered_overdue",
    )

    @api.model
    def _quoter_unanswered_days(self):
        """Plazo configurado en Ajustes del cotizador. 0 o vacío desactiva la alerta."""
        value = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param(QUOTER_UNANSWERED_DAYS_PARAM, QUOTER_UNANSWERED_DAYS_DEFAULT)
        )
        try:
            return max(int(value or 0), 0)
        except (TypeError, ValueError):
            return QUOTER_UNANSWERED_DAYS_DEFAULT

    @api.depends("quoter_workflow_state", "quoter_sent_to_client_date")
    def _compute_quoter_unanswered(self):
        today = fields.Date.context_today(self)
        limit = self._quoter_unanswered_days()
        for order in self:
            days = 0
            if order.quoter_workflow_state == "enviado_cliente" and order.quoter_sent_to_client_date:
                sent_day = fields.Date.context_today(order, order.quoter_sent_to_client_date)
                days = max((today - sent_day).days, 0)
            order.quoter_days_in_sent_state = days
            order.quoter_unanswered_overdue = bool(
                limit and order.quoter_workflow_state == "enviado_cliente" and days >= limit
            )

    def _search_quoter_unanswered_overdue(self, operator, value):
        limit = self._quoter_unanswered_days()
        overdue = [("id", "=", 0)]
        if limit:
            overdue = [
                ("quoter_workflow_state", "=", "enviado_cliente"),
                ("quoter_sent_to_client_date", "<=", fields.Datetime.now() - timedelta(days=limit)),
            ]
        positive = (operator == "=") == bool(value)
        if positive:
            return overdue
        return ["!"] + overdue if len(overdue) == 1 else ["!", "&"] + overdue

    def _quoter_workflow_transition(self, new_state, rejection_reason=None, chatter_body=None):
        old_state = self.quoter_workflow_state
        res = super()._quoter_workflow_transition(
            new_state, rejection_reason=rejection_reason, chatter_body=chatter_body
        )
        if new_state == "enviado_cliente":
            self.with_context(quoter_workflow_transition=True).write(
                {
                    "quoter_sent_to_client_date": fields.Datetime.now(),
                    "quoter_sent_to_client_user_id": self.env.user.id,
                    "quoter_unanswered_alert_date": False,
                }
            )
        elif old_state == "enviado_cliente":
            # El cliente respondió: las alertas pendientes ya no tienen sentido.
            self._quoter_unanswered_activities().sudo().unlink()
        return res

    def _quoter_unanswered_activities(self):
        activity_type = self.env.ref(QUOTER_UNANSWERED_ACTIVITY_TYPE, raise_if_not_found=False)
        if not activity_type or not self:
            return self.env["mail.activity"]
        return self.env["mail.activity"].sudo().search(
            [
                ("res_model", "=", self._name),
                ("res_id", "in", self.ids),
                ("activity_type_id", "=", activity_type.id),
            ]
        )

    def _quoter_unanswered_responsibles(self):
        """Quién recibe la alerta: el usuario de Contratos que envió la propuesta.

        Si ya no está activo o dejó de tener el perfil Contratos, la alerta va a todos
        los usuarios activos de Contratos para que la propuesta no quede sin dueño.
        """
        self.ensure_one()
        group = self.env.ref("quoter.group_quoter_contratos", raise_if_not_found=False)
        sender = self.quoter_sent_to_client_user_id
        if sender and sender.active and (not group or group in sender.groups_id):
            return sender
        if not group:
            return self.env["res.users"]
        return group.users.filtered(lambda u: u.active and not u.share)

    @api.model
    def _cron_quoter_unanswered_proposals(self):
        """Tarea programada: alerta a Contratos por propuestas sin respuesta del cliente.

        Crea una actividad cuando la propuesta cumple el plazo configurado en
        Enviada al Cliente. Si la actividad se marca como hecha y el cliente sigue sin
        responder, vuelve a alertar al cumplirse otra vez el plazo desde la última alerta.
        """
        limit = self._quoter_unanswered_days()
        activity_type = self.env.ref(QUOTER_UNANSWERED_ACTIVITY_TYPE, raise_if_not_found=False)
        if not limit or not activity_type:
            return
        threshold = fields.Datetime.now() - timedelta(days=limit)
        orders = self.search(
            [
                ("is_quotation", "=", True),
                ("quoter_workflow_state", "=", "enviado_cliente"),
                ("quoter_sent_to_client_date", "<=", threshold),
                "|",
                ("quoter_unanswered_alert_date", "=", False),
                ("quoter_unanswered_alert_date", "<=", threshold),
            ],
            order="quoter_sent_to_client_date asc",
        )
        pending = orders._quoter_unanswered_activities()
        orders_with_pending = set(pending.mapped("res_id"))
        for order in orders.filtered(lambda o: o.id not in orders_with_pending):
            order._quoter_create_unanswered_activity(activity_type)

    def _quoter_create_unanswered_activity(self, activity_type):
        self.ensure_one()
        users = self._quoter_unanswered_responsibles()
        if not users:
            return False
        days = self.quoter_days_in_sent_state
        note = _(
            "La propuesta lleva %(days)s días en Enviada al Cliente sin respuesta. "
            "Hacer seguimiento con el cliente y, si se retoma, revisar si hay que "
            "actualizar la tarifa."
        ) % {"days": days}
        for user in users:
            self.activity_schedule(
                activity_type_id=activity_type.id,
                summary=_("Propuesta sin respuesta (%s días)") % days,
                note=note,
                user_id=user.id,
                date_deadline=fields.Date.context_today(self),
            )
        self.with_context(quoter_workflow_transition=True).write(
            {"quoter_unanswered_alert_date": fields.Datetime.now()}
        )
        return True
