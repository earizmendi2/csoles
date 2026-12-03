import hashlib

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    soles_active = fields.Boolean(related="pricelist_id.soles_dynamic", string="Control de Precios")
    soles_requires_approval = fields.Boolean(
        "Requiere aprobación de descuento", compute="_compute_soles_requires_approval", store=True)
    soles_max_excess = fields.Float("Máx. puntos fuera de rango", digits=(16, 2),
                                    compute="_compute_soles_requires_approval", store=True)
    soles_approval_state = fields.Selection([
        ("none", "No requiere"),
        ("required", "Por solicitar"),
        ("pending", "Pendiente de aprobación"),
        ("approved", "Aprobada"),
        ("rejected", "Rechazada"),
    ], string="Aprobación de descuento", default="none", copy=False, tracking=True, index=True)
    soles_blocked = fields.Boolean("Bloqueada por descuento", compute="_compute_soles_blocked")
    soles_request_ids = fields.One2many("soles.approval.request", "order_id",
                                        string="Solicitudes de aprobación")
    soles_current_request_id = fields.Many2one("soles.approval.request",
                                               compute="_compute_soles_current_request",
                                               string="Solicitud vigente")
    soles_can_decide = fields.Boolean(compute="_compute_soles_current_request")

    @api.depends("order_line.soles_out_of_range", "order_line.soles_excess")
    def _compute_soles_requires_approval(self):
        for order in self:
            out = order.order_line.filtered("soles_out_of_range")
            order.soles_requires_approval = bool(out) and not order._soles_is_approval_exempt()
            order.soles_max_excess = max(out.mapped("soles_excess") or [0.0])

    @api.depends("soles_requires_approval", "soles_approval_state", "state")
    def _compute_soles_blocked(self):
        for order in self:
            order.soles_blocked = bool(order.state in ("draft", "sent") and order.soles_requires_approval)

    @api.depends("soles_request_ids.state")
    @api.depends_context("uid")
    def _compute_soles_current_request(self):
        for order in self:
            req = order.soles_request_ids.filtered(lambda r: r.state == "pending")[:1]
            order.soles_current_request_id = req
            order.soles_can_decide = bool(req and req.can_decide)

    # ------------------------------------------------------------------
    # Ciclo de aprobación
    # ------------------------------------------------------------------
    def _soles_is_approval_exempt(self):
        """Hook: órdenes que no pasan por aprobación (el eCommerce lo extiende)."""
        self.ensure_one()
        return False

    def _soles_approval_signature(self):
        self.ensure_one()
        parts = [f"{l.id}:{l.product_id.id}:{l.soles_equiv_discount:.4f}"
                 for l in self.order_line.filtered("soles_out_of_range").sorted("id")]
        return hashlib.sha1("|".join(parts).encode()).hexdigest()

    def _soles_auto_request(self):
        return self.env["ir.config_parameter"].sudo().get_param(
            "soles_pricing.auto_request_approval", "False") not in ("False", "0", "")

    def _soles_sync_approval(self):
        """Mantiene la solicitud de aprobación alineada con las líneas fuera de rango."""
        if self.env.context.get("soles_no_sync"):
            return
        for order in self.with_context(soles_no_sync=True):
            if order.state not in ("draft", "sent"):
                continue
            order.flush_recordset()
            order.order_line.flush_recordset()
            pending = order.soles_request_ids.filtered(lambda r: r.state == "pending")
            if not order.soles_requires_approval:
                if pending:
                    pending.action_cancel()
                    order.message_post(body=_("Las líneas volvieron al rango permitido; "
                                              "se canceló la solicitud de aprobación."))
                approved = order.soles_request_ids.filtered(lambda r: r.state == "approved")
                new_state = "approved" if approved and order.order_line.filtered(
                    lambda l: l.soles_approved_equiv) else "none"
                if order.soles_approval_state != new_state:
                    order.soles_approval_state = new_state
                continue
            signature = order._soles_approval_signature()
            if pending and pending.signature == signature:
                continue
            if pending:
                pending.action_cancel()
                order.message_post(body=_("Se modificaron los descuentos; la solicitud %s se canceló.",
                                          pending.name))
            last_rejected = order.soles_request_ids.filtered(lambda r: r.state == "rejected")[:1]
            if last_rejected and last_rejected.signature == signature:
                order.soles_approval_state = "rejected"
                continue
            if order._soles_auto_request():
                self.env["soles.approval.request"]._soles_create_for_order(order)
                order.soles_approval_state = "pending"
            else:
                order.soles_approval_state = "required"

    def _soles_on_request_approved(self, request):
        self.ensure_one()
        order = self.with_context(soles_no_sync=True)
        for rline in request.line_ids:
            line = rline.sale_line_id
            if line:
                line.soles_approved_equiv = max(line.soles_approved_equiv,
                                                rline.requested_equiv_discount + 0.0001)
        order.flush_recordset()
        order.soles_approval_state = "approved"
        order.message_post(
            body=_("Descuento aprobado (%s). La cotización está liberada para enviar, imprimir "
                   "y confirmar.", request.name),
            partner_ids=order.user_id.partner_id.ids, subtype_xmlid="mail.mt_comment")
        if order.user_id:
            order.activity_schedule(
                "soles_pricing.mail_activity_soles_discount_result", user_id=order.user_id.id,
                summary=_("Descuento aprobado: %s", order.name),
                note=_("Tu cotización fue aprobada. Ya puedes enviarla, imprimirla o confirmarla."))

    def _soles_on_request_rejected(self, request):
        self.ensure_one()
        order = self.with_context(soles_no_sync=True)
        order.soles_approval_state = "rejected"
        order.message_post(
            body=_("Descuento rechazado (%(req)s). Motivo: %(c)s. Ajusta los descuentos para "
                   "volver a solicitar.", req=request.name, c=request.decision_comment or ""),
            partner_ids=order.user_id.partner_id.ids, subtype_xmlid="mail.mt_comment")
        if order.user_id:
            order.activity_schedule(
                "soles_pricing.mail_activity_soles_discount_result", user_id=order.user_id.id,
                summary=_("Descuento rechazado: %s", order.name),
                note=request.decision_comment or "")

    def action_soles_request_approval(self):
        """Abre la confirmación: qué líneas, cuánto exceden y a quién se enviará."""
        self.ensure_one()
        self._soles_check_can_request()
        wizard = self.env["soles.approval.send.wizard"].create({"order_id": self.id})
        return {
            "type": "ir.actions.act_window",
            "name": _("Enviar descuento a aprobación"),
            "res_model": "soles.approval.send.wizard",
            "res_id": wizard.id,
            "view_mode": "form",
            "target": "new",
        }

    def _soles_check_can_request(self):
        for order in self:
            if not order.soles_requires_approval:
                raise UserError(_("La cotización %s no tiene descuentos fuera de rango.", order.name))
            if order.soles_current_request_id:
                raise UserError(_("Ya existe una solicitud pendiente para %s.", order.name))

    def _soles_send_approval_request(self, justification=False):
        self._soles_check_can_request()
        for order in self:
            self.env["soles.approval.request"]._soles_create_for_order(order, justification)
            order.with_context(soles_no_sync=True).soles_approval_state = "pending"
        return True

    def action_soles_approve(self):
        self.ensure_one()
        return self.soles_current_request_id.with_context(soles_decision="approve").action_open_decision()

    def action_soles_reject(self):
        self.ensure_one()
        return self.soles_current_request_id.with_context(soles_decision="reject").action_open_decision()

    def action_soles_reset_discounts(self):
        """Regresa todas las líneas al descuento sugerido."""
        lines = self.order_line.filtered("soles_active")
        lines.write({"soles_manual_discount": False, "soles_manual_product_id": False})
        lines.with_context(soles_reset_discount=True)._compute_discount()
        self._soles_sync_approval()
        return True

    def write(self, vals):
        res = super().write(vals)
        if {"partner_id", "pricelist_id", "order_line"} & set(vals) and not self.env.context.get("soles_no_sync"):
            self._soles_sync_approval()
        return res

    # ------------------------------------------------------------------
    # Avisos al vendedor: se cierran solos al abrir la cotización
    # ------------------------------------------------------------------
    def web_read(self, specification):
        result = super().web_read(specification)
        if len(self) == 1 and not self.env.context.get("soles_no_autoclose"):
            try:
                self._soles_close_seller_notices()
            except Exception:  # nunca impedir abrir la cotización por esto
                pass
        return result

    def _soles_close_seller_notices(self):
        """Marca como hechas las actividades de resultado de aprobación del usuario
        actual y como leídas sus notificaciones de bandeja de esta cotización."""
        self.ensure_one()
        user = self.env.user
        activity_type = self.env.ref("soles_pricing.mail_activity_soles_discount_result",
                                     raise_if_not_found=False)
        if activity_type:
            activities = self.env["mail.activity"].sudo().search([
                ("res_model", "=", "sale.order"), ("res_id", "=", self.id),
                ("user_id", "=", user.id), ("activity_type_id", "=", activity_type.id)])
            if activities:
                activities.action_feedback(feedback=_("Visto por %s", user.name))
        notifications = self.env["mail.notification"].sudo().search([
            ("res_partner_id", "=", user.partner_id.id), ("is_read", "=", False),
            ("mail_message_id.model", "=", "sale.order"), ("mail_message_id.res_id", "=", self.id)])
        if notifications:
            notifications.mail_message_id.with_user(user).set_message_done()

    # ------------------------------------------------------------------
    # Bloqueos
    # ------------------------------------------------------------------
    def _soles_check_not_blocked(self, action_label):
        blocked = self.filtered("soles_blocked")
        if blocked:
            raise UserError(_(
                "No puedes %(action)s la cotización %(orders)s: tiene descuentos fuera de rango "
                "pendientes de aprobación.", action=action_label,
                orders=", ".join(blocked.mapped("name"))))

    def _soles_wizard_if_required(self):
        """Si falta enviar la solicitud, en vez de un error se abre la confirmación."""
        if len(self) == 1 and self.soles_blocked and self.soles_approval_state == "required":
            return self.action_soles_request_approval()
        return False

    def action_confirm(self):
        wizard = self._soles_wizard_if_required()
        if wizard:
            return wizard
        self._soles_check_not_blocked(_("confirmar"))
        res = super().action_confirm()
        self.order_line.filtered("soles_active").write({"soles_frozen": True})
        return res

    def action_quotation_send(self):
        wizard = self._soles_wizard_if_required()
        if wizard:
            return wizard
        self._soles_check_not_blocked(_("enviar"))
        return super().action_quotation_send()

    def action_preview_sale_order(self):
        self._soles_check_not_blocked(_("previsualizar en portal"))
        return super().action_preview_sale_order()

    def _create_invoices(self, grouped=False, final=False, date=None):
        self._soles_check_not_blocked(_("facturar"))
        return super()._create_invoices(grouped=grouped, final=final, date=date)

    def _recompute_prices(self):
        """'Actualizar precios' no debe borrar los descuentos capturados por el vendedor."""
        manual = {l.id: l.discount for l in self.order_line
                  if l.soles_active and l._soles_has_manual_discount()}
        res = super()._recompute_prices()
        for line in self.order_line:
            if line.id in manual:
                line.discount = manual[line.id]
        return res

    # ------------------------------------------------------------------
    # API externa
    # ------------------------------------------------------------------
    def api_get_discount_status(self):
        """Estado de precios/descuentos y aprobación de las cotizaciones."""
        return [{
            "order_id": o.id,
            "name": o.name,
            "state": o.state,
            "approval_state": o.soles_approval_state,
            "blocked": o.soles_blocked,
            "max_excess_points": o.soles_max_excess,
            "pending_request_id": o.soles_current_request_id.id or False,
            "lines": o.order_line._soles_api_payload(),
        } for o in self]

    def api_set_line_discounts(self, discounts):
        """Aplica descuentos del vendedor por línea.

        :param discounts: dict {line_id: descuento_%} o lista [{'line_id', 'discount'}]
        :return: estado actualizado (incluye si quedó pendiente de aprobación)
        """
        if isinstance(discounts, dict):
            items = [{"line_id": int(k), "discount": v} for k, v in discounts.items()]
        else:
            items = discounts
        for item in items:
            line = self.order_line.filtered(lambda l: l.id == item["line_id"])
            if not line:
                raise UserError(_("La línea %s no pertenece a la cotización.", item["line_id"]))
            line.write({"discount": item["discount"]})
        return self.api_get_discount_status()

    def api_request_approval(self, justification=False):
        """Envía la solicitud de aprobación (sin asistente)."""
        return self._soles_send_approval_request(justification)

    def api_reset_discounts(self):
        return self.action_soles_reset_discounts()
