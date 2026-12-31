# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html)

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

QUOTER_WORKFLOW_STATE_SELECTION = [
    ("en_preparacion", "En Elaboración"),
    ("en_aprobacion", "En Aprobación"),
    ("aprobado_interno", "Aprobada Interna"),
    ("enviado_cliente", "Enviada al Cliente"),
    ("aprobado_cliente", "Aceptada"),
    ("rechazado_cliente", "Rechazada"),
    ("archivada", "Archivada"),
]

# Únicas transiciones posibles: la cotización no puede saltear estados.
QUOTER_WORKFLOW_TRANSITIONS = {
    "en_preparacion": frozenset({"en_aprobacion"}),
    "en_aprobacion": frozenset({"aprobado_interno", "en_preparacion"}),
    "aprobado_interno": frozenset({"enviado_cliente"}),
    "enviado_cliente": frozenset({"aprobado_cliente", "rechazado_cliente"}),
    "aprobado_cliente": frozenset(),
    # Ramas del rechazo: las deciden Contratos o el Socio asignado.
    "rechazado_cliente": frozenset({"archivada", "en_preparacion", "en_aprobacion"}),
    "archivada": frozenset(),
}

# Ramas disponibles desde «Rechazada»: clave de la rama → estado destino.
QUOTER_REJECTION_BRANCHES = {
    "archive": "archivada",
    "preparation": "en_preparacion",
    "approval": "en_aprobacion",
}

# Estados en los que nadie edita la cotización; solo se cambia de estado con los botones.
QUOTER_WORKFLOW_LOCKED_STATES = frozenset(
    {
        "aprobado_interno",
        "enviado_cliente",
        "aprobado_cliente",
        "rechazado_cliente",
        "archivada",
    }
)

QUOTER_WORKFLOW_TRANSITION_FIELDS = frozenset(
    {
        "quoter_workflow_state",
        "quoter_rejection_reason",
        # Seguimiento de la propuesta enviada al cliente (fecha, quién la envió y
        # última alerta por falta de respuesta): lo escriben el flujo y la tarea programada.
        "quoter_sent_to_client_date",
        "quoter_sent_to_client_user_id",
        "quoter_unanswered_alert_date",
        "message_follower_ids",
        "access_token",
    }
)

# Campos del bloque de área que el socio aprobador puede cambiar en «En Aprobación»:
# Descuento %, Recargo % y el Gerente Responsable del área.
QUOTER_WORKFLOW_APROBADOR_BLOCK_FIELDS = frozenset(
    {
        "global_discount_amount",
        "global_surcharge_amount",
        "manager_id",
    }
)

# El Gerente Responsable de cada área es editable hasta que la cotización pasa a
# «Aprobada Interna». En «En Elaboración» lo edita el Cotizador (como el resto del
# contenido); en «En Aprobación», el socio aprobador.
QUOTER_WORKFLOW_MANAGER_EDITABLE_STATES = ("en_preparacion", "en_aprobacion")


class SaleOrderQuoterWorkflow(models.Model):
    _inherit = "sale.order"

    quoter_workflow_state = fields.Selection(
        selection=QUOTER_WORKFLOW_STATE_SELECTION,
        string="Estado cotización",
        default="en_preparacion",
        copy=False,
        readonly=True,
        help="Estado de la propuesta. Solo cambia con los botones del flujo; cada cambio "
        "queda en el historial con usuario y fecha.",
    )
    quoter_rejection_reason = fields.Text(
        string="Motivo de rechazo",
        copy=False,
        tracking=True,
        help="Obligatorio al devolver o rechazar la cotización.",
    )
    quoter_workflow_can_edit_content = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    quoter_workflow_can_edit_adjustments = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    quoter_workflow_can_transition = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    quoter_user_is_cotizador_profile = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    quoter_user_is_aprobador_profile = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    quoter_user_is_contratos_profile = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    quoter_user_is_assigned_approver = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    # Visibilidad de los botones: solo los ve quien puede ejecutar la acción.
    quoter_can_submit_for_approval = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    quoter_can_approve_or_return = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    quoter_can_send_to_client = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    quoter_can_register_client_answer = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    quoter_can_branch_rejection = fields.Boolean(
        compute="_compute_quoter_workflow_permissions",
    )
    # Compatibilidad: lo referencian vistas guardadas de versiones anteriores, que Odoo
    # valida al actualizar el módulo antes de reemplazarlas. Ya no se usa.
    quoter_can_resume_preparation = fields.Boolean(
        compute="_compute_quoter_can_resume_preparation",
    )

    @api.model
    def _quoter_workflow_state_label(self, state):
        return dict(QUOTER_WORKFLOW_STATE_SELECTION).get(state, state or "")

    def _quoter_workflow_has_group(self, xml_id):
        return self.env.user.has_group(xml_id)

    def _quoter_user_is_cotizador_profile(self):
        """Perfil Cotizador: solo grupo cotizador."""
        return self.env.user.has_group("quoter.group_quoter_cotizador")

    def _quoter_user_is_aprobador_profile(self):
        """Perfil Aprobador: grupo aprobador."""
        return self.env.user.has_group("quoter.group_quoter_aprobador")

    def _quoter_user_is_contratos_profile(self):
        """Perfil Contratos: grupo contratos."""
        return self.env.user.has_group("quoter.group_quoter_contratos")

    def _quoter_user_can_branch_rejection(self):
        """Contratos o el Socio asignado deciden qué pasa con una propuesta Rechazada."""
        self.ensure_one()
        return bool(
            self._quoter_user_is_contratos_profile()
            or (self.quoter_partner_id and self.quoter_partner_id == self.env.user)
        )

    def _quoter_user_is_assigned_approver(self):
        """El usuario es el Socio asignado de la cotización y tiene perfil Aprobador.

        Solo ese usuario aprueba o devuelve la cotización en «En Aprobación».
        """
        self.ensure_one()
        return bool(
            self.quoter_partner_id
            and self.quoter_partner_id == self.env.user
            and self._quoter_user_is_aprobador_profile()
        )

    @api.depends(
        "is_quotation",
        "quoter_workflow_state",
        "quoter_manager_id",
        "quoter_partner_id",
    )
    def _compute_quoter_workflow_permissions(self):
        button_flags = (
            "quoter_can_submit_for_approval",
            "quoter_can_approve_or_return",
            "quoter_can_send_to_client",
            "quoter_can_register_client_answer",
            "quoter_can_branch_rejection",
        )
        for order in self:
            if not order.is_quotation:
                order.quoter_workflow_can_edit_content = True
                order.quoter_workflow_can_edit_adjustments = True
                order.quoter_workflow_can_transition = True
                order.quoter_user_is_cotizador_profile = False
                order.quoter_user_is_aprobador_profile = False
                order.quoter_user_is_contratos_profile = False
                order.quoter_user_is_assigned_approver = False
                for flag in button_flags:
                    order[flag] = False
                continue
            is_cotizador = order._quoter_user_is_cotizador_profile()
            is_aprobador = order._quoter_user_is_aprobador_profile()
            is_contratos = order._quoter_user_is_contratos_profile()
            is_approver = order._quoter_user_is_assigned_approver()
            state = order.quoter_workflow_state or "en_preparacion"
            order.quoter_user_is_cotizador_profile = is_cotizador
            order.quoter_user_is_aprobador_profile = is_aprobador
            order.quoter_user_is_contratos_profile = is_contratos
            order.quoter_user_is_assigned_approver = is_approver
            order.quoter_workflow_can_edit_content = bool(
                is_cotizador and state == "en_preparacion"
            )
            order.quoter_workflow_can_edit_adjustments = bool(
                is_approver and state == "en_aprobacion"
            )
            order.quoter_workflow_can_transition = bool(
                is_cotizador or is_approver or is_contratos
            )
            order.quoter_can_submit_for_approval = bool(
                is_cotizador and state == "en_preparacion"
            )
            order.quoter_can_approve_or_return = bool(
                is_approver and state == "en_aprobacion"
            )
            order.quoter_can_send_to_client = bool(
                is_contratos and state == "aprobado_interno"
            )
            order.quoter_can_register_client_answer = bool(
                is_contratos and state == "enviado_cliente"
            )
            order.quoter_can_branch_rejection = bool(
                state == "rechazado_cliente" and order._quoter_user_can_branch_rejection()
            )

    def _compute_quoter_can_resume_preparation(self):
        self.quoter_can_resume_preparation = False

    def _quoter_workflow_only_transition_vals(self, vals):
        return set(vals.keys()).issubset(QUOTER_WORKFLOW_TRANSITION_FIELDS)

    def _quoter_workflow_only_adjustment_vals(self, vals):
        allowed_top = {
            "quoter_area_block_ids",
            "message_follower_ids",
            "access_token",
        }
        keys = set(vals.keys())
        if not keys.issubset(allowed_top):
            return False
        if "quoter_area_block_ids" not in vals:
            return True
        return self._quoter_workflow_block_commands_only_adjustments(
            vals["quoter_area_block_ids"]
        )

    @api.model
    def _quoter_workflow_block_commands_only_adjustments(self, commands):
        if not commands:
            return True
        allowed = QUOTER_WORKFLOW_APROBADOR_BLOCK_FIELDS
        for cmd in commands:
            if not isinstance(cmd, (list, tuple)) or len(cmd) < 1:
                continue
            op = cmd[0]
            if op == 0:
                values = cmd[2] if len(cmd) > 2 else {}
                if set(values.keys()) - allowed:
                    return False
            elif op == 1:
                values = cmd[2] if len(cmd) > 2 else {}
                if set(values.keys()) - allowed:
                    return False
            elif op in (2, 3, 4, 5, 6):
                return False
        return True

    def _quoter_workflow_check_state_change(self, vals):
        """El estado solo cambia por las transiciones definidas, desde los botones.

        Se rechaza cualquier escritura directa del estado (importación, RPC, otra
        pantalla) y cualquier salto de estado. Solo el superusuario técnico (``env.su``:
        migraciones, procesos internos) queda exceptuado.
        """
        if "quoter_workflow_state" not in vals or self.env.su:
            return
        new_state = vals.get("quoter_workflow_state")
        for order in self:
            old_state = order.quoter_workflow_state or "en_preparacion"
            if new_state == old_state:
                continue
            if not self.env.context.get("quoter_workflow_transition"):
                raise AccessError(
                    _(
                        "El estado de la cotización solo puede cambiarse con los botones "
                        "del flujo."
                    )
                )
            if new_state not in QUOTER_WORKFLOW_TRANSITIONS.get(old_state, ()):
                raise UserError(
                    _(
                        "No se puede pasar la cotización de «%(old)s» a «%(new)s»: "
                        "no es una transición permitida."
                    )
                    % {
                        "old": order._quoter_workflow_state_label(old_state),
                        "new": order._quoter_workflow_state_label(new_state),
                    }
                )

    def _quoter_validate_workflow_write_access(self, vals):
        self.ensure_one()
        if not self.is_quotation or not isinstance(self.id, int):
            return
        state = self.quoter_workflow_state or "en_preparacion"
        # El perfil Cotizador confirma el pedido en cualquier estado del flujo: la
        # confirmación escribe state/date_order (y luego cuenta analítica, done, etc.),
        # que el bloqueo de estados terminales rechazaría. El contexto lo pone
        # ``sale.order.action_confirm``, así que la excepción vale solo en ese flujo.
        if self.env.context.get("quoter_confirm_bypass_workflow_lock") and (
            self.env.context.get("quoter_client_acceptance")
            or self._quoter_user_is_cotizador_profile()
        ):
            return
        if self._quoter_workflow_derived_recompute_allowed():
            return
        if self.env.context.get("quoter_workflow_transition"):
            if not self._quoter_workflow_only_transition_vals(vals):
                raise AccessError(
                    _("Solo puede cambiar el estado de la cotización en esta acción.")
                )
            return
        # Desde «Aprobada Interna» ningún perfil puede editar campos.
        if state in QUOTER_WORKFLOW_LOCKED_STATES:
            raise AccessError(
                _(
                    "No se puede modificar la cotización en el estado «%s». "
                    "El registro está bloqueado."
                )
                % self._quoter_workflow_state_label(state)
            )
        if (
            self._quoter_user_is_contratos_profile()
            and not self._quoter_user_is_cotizador_profile()
            and not self._quoter_user_is_assigned_approver()
        ):
            raise AccessError(
                _("El perfil Contratos solo puede cambiar el estado de la cotización mediante los botones de acción.")
            )
        if self._quoter_workflow_can_edit_content():
            return
        if (
            state == "en_aprobacion"
            and self._quoter_user_is_assigned_approver()
            and self._quoter_workflow_only_adjustment_vals(vals)
        ):
            return
        raise AccessError(
            _(
                "No puede modificar esta cotización en el estado «%s» con su perfil actual."
            )
            % self._quoter_workflow_state_label(state)
        )

    def _quoter_workflow_is_restricted_aprobador(self):
        """True si en este registro el usuario solo puede tocar los campos de aprobación.

        Es el caso del socio aprobador en «En Aprobación»: no puede editar contenido,
        solo Descuento %, Recargo % y el Gerente Responsable de cada área.
        """
        self.ensure_one()
        if not self.is_quotation or not isinstance(self.id, int):
            return False
        if self._quoter_workflow_can_edit_content():
            return False
        return bool(
            self.quoter_workflow_state == "en_aprobacion"
            and self._quoter_user_is_assigned_approver()
        )

    @api.model
    def _quoter_workflow_sanitize_block_commands_adjustments(self, commands):
        """Deja solo comandos (1, id, {campos permitidos}) sobre bloques existentes.

        Los campos permitidos son los de ``QUOTER_WORKFLOW_APROBADOR_BLOCK_FIELDS``.
        Descarta cualquier otro campo del bloque (p. ej. ecos de order_line_ids) y
        cualquier comando de alta/baja/enlace de bloques.
        """
        if not commands:
            return []
        allowed = QUOTER_WORKFLOW_APROBADOR_BLOCK_FIELDS
        out = []
        for cmd in commands:
            if not isinstance(cmd, (list, tuple)) or len(cmd) < 1:
                continue
            if cmd[0] == 1 and len(cmd) > 2 and isinstance(cmd[2], dict):
                kept = {
                    k: cmd[2][k]
                    for k in allowed
                    if k in cmd[2]
                }
                if kept:
                    out.append((1, cmd[1], kept))
            # op 0/2/3/4/5/6: descartados (el Aprobador no crea/borra/reordena bloques)
        return out

    def _quoter_workflow_sanitize_restricted_vals(self, vals):
        """Reduce el vals del socio aprobador a lo único editable en los bloques.

        El cliente web arrastra campos ocultos (note, internal_notes) y ecos de líneas
        que harían fallar el guard; aquí se descartan silenciosamente porque ese perfil
        no puede modificarlos de todos modos.
        """
        if not vals or self.env.context.get("quoter_workflow_transition"):
            return vals
        quotations = self.filtered(
            lambda o: o.is_quotation and isinstance(o.id, int)
        )
        if not quotations:
            return vals
        restricted = quotations.filtered(
            lambda o: o._quoter_workflow_is_restricted_aprobador()
        )
        # Solo saneamos si TODOS los registros-cotización del write están en el caso
        # restringido; de lo contrario dejamos que el guard normal decida.
        if not restricted or len(restricted) != len(quotations):
            return vals
        allowed_top = {"quoter_area_block_ids", "message_follower_ids", "access_token"}
        clean = {k: v for k, v in vals.items() if k in allowed_top}
        if "quoter_area_block_ids" in clean:
            clean["quoter_area_block_ids"] = (
                self._quoter_workflow_sanitize_block_commands_adjustments(
                    clean["quoter_area_block_ids"]
                )
            )
            if not clean["quoter_area_block_ids"]:
                clean.pop("quoter_area_block_ids")
        return clean

    def _quoter_workflow_can_edit_content(self):
        self.ensure_one()
        return (
            self.quoter_workflow_can_edit_content
            or self._quoter_workflow_derived_recompute_allowed()
        )

    def _quoter_workflow_derived_recompute_allowed(self):
        """Recálculo del nivel por cambio de configuración (botón del área).

        Lo ejecuta un administrador del cotizador aunque no tenga perfil Cotizador,
        y solo sobre cotizaciones que todavía están en elaboración.
        """
        self.ensure_one()
        return bool(
            self.env.context.get("quoter_recompute_derived_levels")
            and (self.quoter_workflow_state or "en_preparacion") == "en_preparacion"
        )

    def _quoter_workflow_transition(self, new_state, rejection_reason=None, chatter_body=None):
        """Cambia el estado por una transición permitida y la registra en el chatter.

        El mensaje lo publica el usuario que ejecuta la acción, así que el historial
        muestra quién hizo el cambio y cuándo.
        """
        self.ensure_one()
        if not self.is_quotation:
            raise UserError(_("Esta acción solo aplica a cotizaciones profesionales."))
        vals = {"quoter_workflow_state": new_state}
        if rejection_reason is not None:
            vals["quoter_rejection_reason"] = rejection_reason
        old_state = self.quoter_workflow_state
        self.with_context(quoter_workflow_transition=True).write(vals)
        body_parts = [
            _(
                "Estado de cotización: %(old)s → %(new)s"
            )
            % {
                "old": self._quoter_workflow_state_label(old_state),
                "new": self._quoter_workflow_state_label(new_state),
            }
        ]
        if rejection_reason:
            body_parts.append(
                _("<b>Motivo:</b> %s") % (rejection_reason or "").strip()
            )
        if chatter_body:
            body_parts.append(chatter_body)
        self._quoter_message_post("<br/>".join(body_parts))

    def _quoter_workflow_require_state(self, state, message):
        self.ensure_one()
        if self.quoter_workflow_state != state:
            raise UserError(message)

    def action_quoter_submit_for_approval(self):
        for order in self:
            order._quoter_workflow_require_state(
                "en_preparacion",
                _("Solo puede enviar a aprobación desde En Elaboración."),
            )
            if not order._quoter_user_is_cotizador_profile():
                raise AccessError(_("Solo el perfil Cotizador puede enviar a aprobación."))
            order._quoter_check_approver_assigned()
            order.quoter_area_block_ids._quoter_check_manager_required()
            order._quoter_workflow_transition("en_aprobacion")
        return True

    def _quoter_check_approver_assigned(self):
        """Antes de pedir aprobación tiene que haber un socio que pueda aprobar."""
        self.ensure_one()
        partner = self.quoter_partner_id
        if not partner:
            raise UserError(
                _("Indique el Socio asignado antes de enviar la cotización a aprobación.")
            )
        aprobador_group = self.env.ref("quoter.group_quoter_aprobador", raise_if_not_found=False)
        if aprobador_group and aprobador_group not in partner.groups_id:
            raise UserError(
                _(
                    "El Socio asignado (%s) debe tener el perfil Quoter - Aprobador para "
                    "poder aprobar la cotización."
                )
                % partner.display_name
            )

    def _quoter_check_assigned_approver(self):
        self.ensure_one()
        if not self._quoter_user_is_assigned_approver():
            raise AccessError(
                _(
                    "Solo el Socio asignado en la cotización, con perfil Aprobador, puede "
                    "aprobarla o devolverla."
                )
            )

    def action_quoter_internal_approve(self):
        for order in self:
            order._quoter_workflow_require_state(
                "en_aprobacion",
                _("Solo puede aprobar internamente desde En Aprobación."),
            )
            order._quoter_check_assigned_approver()
            order._quoter_workflow_transition("aprobado_interno")
        return True

    def action_quoter_send_to_client(self):
        for order in self:
            order._quoter_workflow_require_state(
                "aprobado_interno",
                _("Solo puede enviar al cliente desde Aprobada Interna."),
            )
            if not order._quoter_user_is_contratos_profile():
                raise AccessError(_("Solo el perfil Contratos puede enviar al cliente."))
            order._quoter_workflow_transition("enviado_cliente")
        return True

    def action_quoter_client_approved(self):
        for order in self:
            order._quoter_workflow_require_state(
                "enviado_cliente",
                _("Solo puede marcar la propuesta como Aceptada desde Enviada al Cliente."),
            )
            if not order._quoter_user_is_contratos_profile():
                raise AccessError(
                    _("Solo el perfil Contratos puede registrar la respuesta del cliente.")
                )
            order._quoter_before_client_acceptance()
            order._quoter_workflow_transition(
                "aprobado_cliente",
                chatter_body=_("Respuesta del cliente registrada: Aceptada."),
            )
            order._quoter_confirm_on_client_acceptance()
            order._quoter_after_client_acceptance()
        return True

    def _quoter_confirm_on_client_acceptance(self):
        """La propuesta Aceptada pasa a orden de venta confirmada.

        Es la única forma de confirmar una cotización del cotizador: la acepta Contratos
        con la respuesta del cliente, no se confirma a mano desde el botón estándar.
        """
        self.ensure_one()
        if self.state not in ("draft", "sent"):
            return
        self.with_context(
            quoter_client_acceptance=True,
            quoter_confirm_bypass_workflow_lock=True,
        ).action_confirm()

    def _quoter_before_client_acceptance(self):
        """Gancho para validar antes de aceptar la propuesta (no cambia nada si falla)."""
        self.ensure_one()

    def _quoter_after_client_acceptance(self):
        """Gancho para lo que se genera al aceptar la propuesta (p. ej. proyectos)."""
        self.ensure_one()

    def action_quoter_open_reject_wizard(self):
        """Abre el asistente de motivo: devolución del socio o rechazo del cliente."""
        self.ensure_one()
        state = self.quoter_workflow_state
        if state == "en_aprobacion":
            self._quoter_check_assigned_approver()
            reject_mode = "internal"
            title = _("Devolver a elaboración")
        elif state == "enviado_cliente":
            if not self._quoter_user_is_contratos_profile():
                raise AccessError(
                    _("Solo el perfil Contratos puede registrar la respuesta del cliente.")
                )
            reject_mode = "client"
            title = _("Marcar como Rechazada")
        else:
            raise UserError(
                _("No puede devolver ni rechazar la cotización en el estado «%s».")
                % self._quoter_workflow_state_label(state)
            )
        return {
            "type": "ir.actions.act_window",
            "name": title,
            "res_model": "quoter.rejection.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_order_id": self.id,
                "default_reject_mode": reject_mode,
            },
        }

    def action_quoter_open_rejection_branch_wizard(self):
        """Abre el asistente para decidir la rama de una propuesta Rechazada.

        La rama llega en el contexto (``quoter_rejection_branch``) desde cada botón.
        """
        self.ensure_one()
        branch = self.env.context.get("quoter_rejection_branch")
        if branch not in QUOTER_REJECTION_BRANCHES:
            raise UserError(_("Rama de rechazo no válida."))
        self._quoter_check_can_branch_rejection()
        titles = {
            "archive": _("Archivar propuesta"),
            "preparation": _("Volver a En Elaboración"),
            "approval": _("Volver a En Aprobación"),
        }
        return {
            "type": "ir.actions.act_window",
            "name": titles[branch],
            "res_model": "quoter.rejection.branch.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_order_id": self.id,
                "default_branch": branch,
            },
        }

    def action_quoter_resume_preparation(self):
        """Reemplazado por las ramas del rechazo.

        Se conserva porque las vistas guardadas de versiones anteriores lo referencian
        y Odoo las valida al actualizar el módulo, antes de reemplazarlas.
        """
        raise UserError(
            _(
                "Para reabrir una propuesta Rechazada use «Volver a En Elaboración» "
                "(Contratos o Socio asignado)."
            )
        )

    def _quoter_check_can_branch_rejection(self):
        self.ensure_one()
        self._quoter_workflow_require_state(
            "rechazado_cliente",
            _("Solo se puede decidir la rama del rechazo desde Rechazada."),
        )
        if not self._quoter_user_can_branch_rejection():
            raise AccessError(
                _(
                    "Solo Contratos o el Socio asignado pueden decidir qué pasa con una "
                    "propuesta Rechazada."
                )
            )

    def _quoter_apply_rejection_branch(self, branch, reason):
        """Ejecuta la rama elegida desde «Rechazada» con su motivo (obligatorio)."""
        self.ensure_one()
        self._quoter_check_can_branch_rejection()
        reason = (reason or "").strip()
        if not reason:
            raise UserError(_("Indique el motivo del rechazo para continuar."))
        new_state = QUOTER_REJECTION_BRANCHES.get(branch)
        if not new_state:
            raise UserError(_("Rama de rechazo no válida."))
        if new_state == "en_aprobacion":
            # Vuelve directo a aprobación (solo cambia el precio): mismas condiciones
            # que al enviar a aprobación desde elaboración.
            self._quoter_check_approver_assigned()
            self.quoter_area_block_ids._quoter_check_manager_required()
        labels = {
            "archive": _("Archivar"),
            "preparation": _("Volver a En Elaboración"),
            "approval": _("Volver a En Aprobación"),
        }
        self._quoter_workflow_transition(
            new_state,
            rejection_reason=reason,
            chatter_body=_("Rama del rechazo: %s.") % labels[branch],
        )

    def _check_quoter_partner_adjustment_write_access(self):
        """Descuento/recargo % por área: socio aprobador en «En Aprobación»."""
        self.ensure_one()
        if self.quoter_workflow_state != "en_aprobacion":
            raise UserError(
                _("Solo puede editar descuentos y recargos en el estado «En Aprobación».")
            )
        if not self._quoter_user_is_aprobador_profile():
            raise UserError(
                _("Solo usuarios del perfil Aprobador pueden editar descuentos y recargos.")
            )
