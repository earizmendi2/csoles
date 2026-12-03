from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class SolesApprovalRule(models.Model):
    """Matriz de aprobación de descuentos.

    Cada regla es un paso. Para una cotización fuera de rango se toman las reglas
    que apliquen al vendedor / equipo y cuyo umbral sea menor a los puntos fuera
    de rango; se ejecutan en orden de secuencia (nivel 1, nivel 2, ...).
    """

    _name = "soles.approval.rule"
    _description = "Matriz de aprobación de descuentos"
    _inherit = ["mail.thread"]
    _order = "sequence, id"

    name = fields.Char("Paso / nivel", required=True, tracking=True)
    sequence = fields.Integer("Orden", default=10, tracking=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", string="Compañía")
    team_ids = fields.Many2many("crm.team", string="Equipos de venta",
                                help="Vacío = aplica a todos los equipos.")
    salesman_ids = fields.Many2many("res.users", "soles_approval_rule_salesman_rel", "rule_id",
                                    "user_id", string="Vendedores",
                                    help="Vacío = aplica a todos los vendedores (del equipo).")
    excess_from = fields.Float(
        "Aplica desde (puntos fuera de rango)", digits=(16, 2), default=0.0, tracking=True,
        help="El paso aplica cuando el descuento rebasa el tope por MÁS de estos puntos. "
             "Ej. 0 = cualquier exceso; 3 = solo excesos mayores a 3 puntos.")
    approver_ids = fields.Many2many("res.users", "soles_approval_rule_approver_rel", "rule_id",
                                    "user_id", string="Aprobadores", tracking=True)
    approver_group_id = fields.Many2one("res.groups", string="Grupo aprobador",
                                        help="Alternativa: cualquier usuario de este grupo puede aprobar.")
    approval_mode = fields.Selection([
        ("any", "Basta con un aprobador"),
        ("all", "Todos los aprobadores"),
    ], default="any", required=True, string="Modo")

    def _soles_applies(self, order, excess):
        self.ensure_one()
        if self.company_id and self.company_id != order.company_id:
            return False
        if self.team_ids and order.team_id not in self.team_ids:
            return False
        if self.salesman_ids and order.user_id not in self.salesman_ids:
            return False
        return excess > self.excess_from

    def _soles_approvers(self):
        self.ensure_one()
        users = self.approver_ids
        if self.approver_group_id:
            users |= self.approver_group_id.users
        return users.filtered(lambda u: u.active and not u.share)


class SolesApprovalRequest(models.Model):
    _name = "soles.approval.request"
    _description = "Solicitud de aprobación de descuento"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char("Folio", required=True, copy=False, readonly=True,
                       default=lambda self: _("Nueva"))
    order_id = fields.Many2one("sale.order", string="Cotización", required=True, ondelete="cascade",
                               index=True, readonly=True)
    partner_id = fields.Many2one(related="order_id.partner_id", store=True, string="Cliente")
    requester_id = fields.Many2one("res.users", string="Vendedor", readonly=True)
    requested_by_id = fields.Many2one("res.users", string="Solicitó", readonly=True,
                                      help="Usuario que envió la solicitud (no puede aprobarla).")
    justification = fields.Text("Justificación del vendedor", readonly=True)
    team_id = fields.Many2one("crm.team", string="Equipo", readonly=True)
    company_id = fields.Many2one(related="order_id.company_id", store=True)
    currency_id = fields.Many2one(related="order_id.currency_id")
    amount_total = fields.Monetary(related="order_id.amount_total", string="Total cotización")
    state = fields.Selection([
        ("pending", "Pendiente"),
        ("approved", "Aprobada"),
        ("rejected", "Rechazada"),
        ("cancel", "Cancelada"),
    ], default="pending", required=True, tracking=True, index=True)
    max_excess = fields.Float("Máx. puntos fuera de rango", digits=(16, 2), readonly=True)
    signature = fields.Char(readonly=True, copy=False)
    line_ids = fields.One2many("soles.approval.request.line", "request_id", string="Líneas", readonly=True)
    step_ids = fields.One2many("soles.approval.step", "request_id", string="Pasos", readonly=True)
    current_step_id = fields.Many2one("soles.approval.step", compute="_compute_current_step",
                                      string="Paso actual")
    current_approver_ids = fields.Many2many("res.users", compute="_compute_current_step",
                                            string="Aprobadores actuales")
    can_decide = fields.Boolean(compute="_compute_current_step")
    decision_comment = fields.Text("Comentario de la decisión", readonly=True)

    @api.depends("step_ids.state", "state")
    @api.depends_context("uid")
    def _compute_current_step(self):
        for req in self:
            step = req.step_ids.filtered(lambda s: s.state == "current")[:1]
            req.current_step_id = step
            req.current_approver_ids = step.approver_ids
            user = self.env.user
            is_own = user in (req.requester_id | req.requested_by_id | req.order_id.user_id)
            req.can_decide = bool(req.state == "pending" and step and not is_own and (
                user in step.approver_ids
                or user.has_group("soles_pricing.group_soles_pricing_manager")))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", _("Nueva")) == _("Nueva"):
                vals["name"] = self.env["ir.sequence"].next_by_code("soles.approval.request") or _("Nueva")
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Construcción
    # ------------------------------------------------------------------
    @api.model
    def _soles_plan_steps(self, order):
        """Pasos de aprobación para la cotización. Nunca incluye al vendedor ni a quien solicita.

        :return: lista de dicts {name, rule, approvers, mode}
        """
        lines = order.order_line.filtered("soles_out_of_range")
        excess = max(lines.mapped("soles_excess") or [0.0])
        excluded = order.user_id | self.env.user
        rules = self.env["soles.approval.rule"].sudo().search([]).filtered(
            lambda r: r._soles_applies(order, excess))
        plan = []
        for rule in rules:
            approvers = rule._soles_approvers() - excluded
            if approvers:
                plan.append({"name": rule.name, "rule": rule, "approvers": approvers,
                             "mode": rule.approval_mode})
        if not plan:
            fallback = self.env.ref("sales_team.group_sale_manager").users.filtered(
                lambda u: u.active and not u.share and order.company_id in u.company_ids) - excluded
            if fallback:
                plan.append({"name": _("Gerencia de ventas (sin matriz configurada)"),
                             "rule": self.env["soles.approval.rule"], "approvers": fallback,
                             "mode": "any"})
        return plan

    @api.model
    def _soles_create_for_order(self, order, justification=False):
        lines = order.order_line.filtered("soles_out_of_range")
        excess = max(lines.mapped("soles_excess") or [0.0])
        plan = self._soles_plan_steps(order)
        if not plan:
            raise UserError(_(
                "No hay ningún aprobador disponible distinto al vendedor para %s. "
                "Configura la Matriz de aprobación en Control de Precios.", order.name))
        steps = [(0, 0, {
            "sequence": i, "rule_id": p["rule"].id or False, "name": p["name"],
            "approver_ids": [(6, 0, p["approvers"].ids)], "approval_mode": p["mode"],
        }) for i, p in enumerate(plan, start=1)]
        request = self.sudo().create({
            "order_id": order.id,
            "requested_by_id": self.env.user.id,
            "justification": justification,
            "requester_id": order.user_id.id or self.env.user.id,
            "team_id": order.team_id.id,
            "max_excess": excess,
            "signature": order._soles_approval_signature(),
            "line_ids": [(0, 0, {
                "sale_line_id": l.id,
                "product_id": l.product_id.id,
                "quantity": l.product_uom_qty,
                "source_label": l.soles_source_label,
                "level_id": l.soles_level_id.id,
                "list_price": l.soles_list_price,
                "max_equiv_discount": l.soles_max_equiv_discount,
                "requested_equiv_discount": l.soles_equiv_discount,
                "excess": l.soles_excess,
                "currency_id": l.currency_id.id,
            }) for l in lines],
            "step_ids": steps,
        })
        request._soles_start_step(request.step_ids.sorted("sequence")[:1])
        body = _("Descuento fuera de rango (%(excess)s puntos). Se envió a aprobación: %(req)s",
                 excess=f"{excess:.2f}", req=request.name)
        if justification:
            body += Markup("<br/>") + _("Justificación: %s", justification)
        order.message_post(body=body)
        return request

    def _soles_start_step(self, step):
        self.ensure_one()
        if not step:
            return
        step.state = "current"
        activity_type = self.env.ref("soles_pricing.mail_activity_soles_discount_approval",
                                     raise_if_not_found=False)
        for user in step.approver_ids:
            self.order_id.sudo().activity_schedule(
                activity_type_id=activity_type.id if activity_type else False,
                summary=_("Aprobar descuento %s", self.name),
                note=_("La cotización %(order)s tiene descuentos fuera de rango "
                       "(máx. %(excess)s puntos). Paso: %(step)s. Justificación: %(why)s",
                       order=self.order_id.name, excess=f"{self.max_excess:.2f}", step=step.name,
                       why=self.justification or "-"),
                user_id=user.id,
            )
        partners = step.approver_ids.partner_id
        if partners:
            self.order_id.sudo().message_post(
                body=_("Se requiere su aprobación de descuento (%(req)s · %(step)s).",
                       req=self.name, step=step.name),
                partner_ids=partners.ids, subtype_xmlid="mail.mt_note")

    def _soles_close_activities(self, feedback):
        activity_type = self.env.ref("soles_pricing.mail_activity_soles_discount_approval",
                                     raise_if_not_found=False)
        for req in self:
            activities = req.order_id.sudo().activity_ids.filtered(
                lambda a: activity_type and a.activity_type_id == activity_type
                and req.name in (a.summary or ""))
            if activities:
                activities.action_feedback(feedback=feedback)

    # ------------------------------------------------------------------
    # Decisión
    # ------------------------------------------------------------------
    def _soles_check_can_decide(self):
        for req in self:
            if req.state != "pending":
                raise UserError(_("La solicitud %s ya no está pendiente.", req.name))
            if self.env.user in (req.requester_id | req.requested_by_id | req.order_id.user_id):
                raise AccessError(_("No puedes aprobar ni rechazar el descuento de tu propia cotización (%s).",
                                    req.name))
            if not req.can_decide:
                raise AccessError(_("No eres aprobador del paso actual de %s.", req.name))

    def action_approve(self, comment=False):
        self._soles_check_can_decide()
        for req in self.sudo():
            step = req.current_step_id
            step.write({"decision_ids": [(4, self.env.user.id)]})
            if step.approval_mode == "all" and (step.approver_ids - step.decision_ids):
                req.message_post(body=_("%(user)s aprobó el paso %(step)s. Faltan aprobadores.",
                                        user=self.env.user.name, step=step.name))
                continue
            step.write({"state": "approved", "decided_by_id": self.env.user.id,
                        "decided_date": fields.Datetime.now(), "comment": comment})
            req._soles_close_activities(_("Aprobado por %s", self.env.user.name))
            next_step = req.step_ids.filtered(lambda s: s.state == "waiting").sorted("sequence")[:1]
            if next_step:
                req.message_post(body=_("Paso %s aprobado. Pasa al siguiente nivel.", step.name))
                req._soles_start_step(next_step)
                continue
            req.write({"state": "approved", "decision_comment": comment})
            req.order_id._soles_on_request_approved(req)
        return True

    def action_reject(self, comment=False):
        if not comment:
            raise UserError(_("Indica el motivo del rechazo."))
        self._soles_check_can_decide()
        for req in self.sudo():
            step = req.current_step_id
            step.write({"state": "rejected", "decided_by_id": self.env.user.id,
                        "decided_date": fields.Datetime.now(), "comment": comment})
            req.step_ids.filtered(lambda s: s.state == "waiting").write({"state": "skipped"})
            req._soles_close_activities(_("Rechazado por %s", self.env.user.name))
            req.write({"state": "rejected", "decision_comment": comment})
            req.order_id._soles_on_request_rejected(req)
        return True

    def action_cancel(self):
        for req in self.sudo().filtered(lambda r: r.state == "pending"):
            req.step_ids.filtered(lambda s: s.state in ("waiting", "current")).write({"state": "skipped"})
            req._soles_close_activities(_("Solicitud cancelada"))
            req.state = "cancel"
        return True

    def action_open_decision(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Decidir aprobación"),
            "res_model": "soles.approval.decision.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id,
                        "default_decision": self.env.context.get("soles_decision", "approve")},
        }

    # ------------------------------------------------------------------
    # API externa
    # ------------------------------------------------------------------
    def api_approve(self, comment=False):
        """Aprueba el paso actual (el usuario de la API debe ser aprobador)."""
        return self.action_approve(comment)

    def api_reject(self, comment):
        """Rechaza la solicitud. `comment` es obligatorio."""
        return self.action_reject(comment)

    @api.model
    def api_pending_for_me(self):
        """Solicitudes pendientes en las que el usuario actual es aprobador del paso actual."""
        reqs = self.search([("state", "=", "pending")]).filtered("can_decide")
        return [{
            "id": r.id, "name": r.name, "order_id": r.order_id.id, "order": r.order_id.name,
            "partner": r.partner_id.name, "requester": r.requester_id.name,
            "max_excess": r.max_excess, "step": r.current_step_id.name,
            "lines": [{"sku": l.product_id.default_code, "product": l.product_id.display_name,
                       "max_equiv_discount": l.max_equiv_discount,
                       "requested_equiv_discount": l.requested_equiv_discount,
                       "excess": l.excess} for l in r.line_ids],
        } for r in reqs]


class SolesApprovalRequestLine(models.Model):
    _name = "soles.approval.request.line"
    _description = "Línea de solicitud de aprobación"

    request_id = fields.Many2one("soles.approval.request", required=True, ondelete="cascade", index=True)
    sale_line_id = fields.Many2one("sale.order.line", string="Línea", ondelete="set null")
    product_id = fields.Many2one("product.product", string="Producto")
    quantity = fields.Float("Cantidad")
    source_label = fields.Char("Origen del precio")
    level_id = fields.Many2one("soles.customer.level", string="Nivel")
    currency_id = fields.Many2one("res.currency")
    list_price = fields.Monetary("Precio lista")
    max_equiv_discount = fields.Float("Tope %", digits=(16, 2))
    requested_equiv_discount = fields.Float("Solicitado %", digits=(16, 2))
    excess = fields.Float("Puntos fuera de rango", digits=(16, 2))


class SolesApprovalStep(models.Model):
    _name = "soles.approval.step"
    _description = "Paso de aprobación"
    _order = "sequence, id"

    request_id = fields.Many2one("soles.approval.request", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer()
    name = fields.Char("Paso")
    rule_id = fields.Many2one("soles.approval.rule", string="Regla")
    approver_ids = fields.Many2many("res.users", "soles_approval_step_user_rel", "step_id", "user_id",
                                    string="Aprobadores")
    approval_mode = fields.Selection([("any", "Uno"), ("all", "Todos")], default="any")
    decision_ids = fields.Many2many("res.users", "soles_approval_step_decision_rel", "step_id",
                                    "user_id", string="Ya aprobaron")
    state = fields.Selection([
        ("waiting", "En espera"),
        ("current", "En curso"),
        ("approved", "Aprobado"),
        ("rejected", "Rechazado"),
        ("skipped", "Omitido"),
    ], default="waiting", required=True)
    decided_by_id = fields.Many2one("res.users", string="Decidió")
    decided_date = fields.Datetime("Fecha")
    comment = fields.Text("Comentario")
