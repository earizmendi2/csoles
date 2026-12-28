from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

APPROVER_TYPES = [
    ("users", "Persona(s) específica(s)"),
    ("group", "Grupo de permisos"),
    ("manager", "Jefe del vendedor (Empleados)"),
    ("team_leader", "Líder del equipo de ventas"),
    ("approval_team", "Equipo de aprobación"),
]
ON_EMPTY = [
    ("skip", "Saltar este paso"),
    ("fallback", "Enviar a aprobadores de respaldo"),
    ("block", "Detener el envío y avisar"),
]
TIMEOUT_ACTIONS = [
    ("remind", "Enviar recordatorio"),
    ("reassign", "Reasignar dentro del equipo"),
    ("escalate", "Subir al siguiente paso"),
]


def _active_internal(users):
    return users.filtered(lambda u: u.active and not u.share)


# ======================================================================
# Equipos de aprobación
# ======================================================================
class SolesApprovalTeam(models.Model):
    """Equipo que se reparte las aprobaciones, al estilo de Mesa de ayuda."""

    _name = "soles.approval.team"
    _description = "Equipo de aprobación"
    _inherit = ["mail.thread"]
    _order = "name"

    name = fields.Char("Equipo", required=True, tracking=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", string="Compañía")
    leader_id = fields.Many2one("res.users", string="Líder del equipo", tracking=True,
                                help="Puede reasignar solicitudes y cambiar la disponibilidad de los integrantes.")
    distribution = fields.Selection([
        ("balanced", "Balanceado por carga"),
        ("round_robin", "Por turnos"),
        ("all", "Todos pueden aprobar"),
    ], string="Reparto", required=True, default="balanced", tracking=True,
        help="Balanceado: a quien tenga menos solicitudes pendientes. Por turnos: rotación equitativa. "
             "Todos: le llega a todo el equipo y aprueba el primero.")
    member_ids = fields.One2many("soles.approval.team.member", "team_id", string="Integrantes")
    member_count = fields.Integer(compute="_compute_counts", string="# Integrantes")
    pending_count = fields.Integer(compute="_compute_counts", string="Pendientes")

    def _compute_counts(self):
        Step = self.env["soles.approval.step"].sudo()
        for team in self:
            team.member_count = len(team.member_ids)
            team.pending_count = Step.search_count([("approval_team_id", "=", team.id), ("state", "=", "current")])

    def _soles_available_users(self, excluded=None):
        self.ensure_one()
        members = self.member_ids.filtered(lambda m: m.available and m.user_id.active and not m.user_id.share)
        if excluded:
            members = members.filtered(lambda m: m.user_id not in excluded)
        return members

    def _soles_pick(self, excluded=None):
        """Elige a quién asignar según el modo de reparto. Devuelve res.users."""
        self.ensure_one()
        members = self._soles_available_users(excluded)
        if not members:
            return self.env["res.users"]
        if self.distribution == "all":
            return members.user_id
        if self.distribution == "balanced":
            Step = self.env["soles.approval.step"].sudo()
            loads = {m.id: Step.search_count([("state", "=", "current"), ("approver_ids", "in", m.user_id.id)])
                     for m in members}
            member = members.sorted(lambda m: (loads[m.id], m.last_assigned or fields.Datetime.from_string(
                "1970-01-01 00:00:00"), m.sequence, m.id))[:1]
        else:
            member = members.sorted(lambda m: (m.last_assigned or fields.Datetime.from_string(
                "1970-01-01 00:00:00"), m.sequence, m.id))[:1]
        member.sudo().last_assigned = fields.Datetime.now()
        return member.user_id

    def _soles_is_leader(self, user):
        self.ensure_one()
        return user == self.leader_id or user.has_group("soles_pricing.group_soles_pricing_manager")


class SolesApprovalTeamMember(models.Model):
    _name = "soles.approval.team.member"
    _description = "Integrante de equipo de aprobación"
    _order = "sequence, id"

    team_id = fields.Many2one("soles.approval.team", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    user_id = fields.Many2one("res.users", string="Aprobador", required=True,
                              domain=[("share", "=", False)])
    available = fields.Boolean("Disponible para aprobar", default=True,
                               help="Apágalo cuando la persona esté de vacaciones o ausente: el reparto la salta.")
    last_assigned = fields.Datetime("Última asignación", readonly=True)
    pending_count = fields.Integer(compute="_compute_pending_count", string="Pendientes")

    _sql_constraints = [("team_user_uniq", "unique(team_id, user_id)", "La persona ya está en el equipo.")]

    def _compute_pending_count(self):
        Step = self.env["soles.approval.step"].sudo()
        for member in self:
            member.pending_count = Step.search_count([
                ("state", "=", "current"), ("approver_ids", "in", member.user_id.id)])

    def write(self, vals):
        if "available" in vals and set(vals) <= {"available"}:
            for member in self:
                user = self.env.user
                if not (user == member.user_id or member.team_id._soles_is_leader(user)):
                    raise AccessError(_("Solo la persona, el líder del equipo o un administrador "
                                        "pueden cambiar la disponibilidad."))
            return super(SolesApprovalTeamMember, self.sudo()).write(vals)
        return super().write(vals)

    def action_toggle_available(self):
        for member in self:
            member.write({"available": not member.available})
        return True


# ======================================================================
# Matriz
# ======================================================================
class SolesApprovalRule(models.Model):
    """Paso de la matriz de aprobación.

    Para una cotización fuera de rango se toman los pasos que apliquen al
    vendedor / equipo y cuyo umbral sea menor a los puntos fuera de rango; se
    ejecutan en orden. Cada paso define cómo se obtiene quién aprueba.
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

    approver_type = fields.Selection(APPROVER_TYPES, string="¿Quién aprueba?", required=True,
                                     default="users", tracking=True)
    approver_ids = fields.Many2many("res.users", "soles_approval_rule_approver_rel", "rule_id",
                                    "user_id", string="Aprobadores", tracking=True)
    approver_group_id = fields.Many2one("res.groups", string="Grupo aprobador")
    manager_levels = fields.Integer(
        "Niveles hacia arriba", default=1,
        help="1 = jefe directo; 2 = jefe del jefe; etc. Se toma del campo Gerente de la ficha de empleado.")
    approval_team_id = fields.Many2one("soles.approval.team", string="Equipo de aprobación")
    approval_mode = fields.Selection([
        ("any", "Basta con un aprobador"),
        ("all", "Todos los aprobadores"),
    ], default="any", required=True, string="Modo")
    on_empty = fields.Selection(ON_EMPTY, string="Si no hay a quién enviar", required=True,
                                default="skip", tracking=True,
                                help="Ej. el vendedor no tiene jefe registrado, el jefe es el mismo vendedor "
                                     "o nadie del equipo está disponible.")
    fallback_user_ids = fields.Many2many("res.users", "soles_approval_rule_fallback_rel", "rule_id",
                                         "user_id", string="Aprobadores de respaldo")
    timeout_hours = fields.Float("Tiempo límite (horas)", default=0.0, tracking=True,
                                 help="0 = sin límite. Se cuenta en horas de calendario o laborales según Ajustes.")
    timeout_action = fields.Selection(TIMEOUT_ACTIONS, string="Al vencer", default="remind", required=True)

    @api.constrains("approver_type", "approver_ids", "approver_group_id", "approval_team_id", "manager_levels")
    def _check_approver_config(self):
        for rule in self:
            if rule.approver_type == "users" and not rule.approver_ids:
                raise ValidationError(_("Indica las personas que aprueban en el paso %s.", rule.name))
            if rule.approver_type == "group" and not rule.approver_group_id:
                raise ValidationError(_("Indica el grupo que aprueba en el paso %s.", rule.name))
            if rule.approver_type == "approval_team" and not rule.approval_team_id:
                raise ValidationError(_("Indica el equipo de aprobación del paso %s.", rule.name))
            if rule.approver_type == "manager" and rule.manager_levels < 1:
                raise ValidationError(_("Los niveles hacia arriba deben ser 1 o más."))

    def _soles_applies(self, order, excess):
        self.ensure_one()
        if self.company_id and self.company_id != order.company_id:
            return False
        if self.team_ids and order.team_id not in self.team_ids:
            return False
        if self.salesman_ids and order.user_id not in self.salesman_ids:
            return False
        return excess > self.excess_from

    @api.model
    def _soles_resolve_manager(self, user, levels, company):
        """Jefe del usuario `levels` niveles arriba. El módulo puente de Empleados lo implementa."""
        return self.env["res.users"]

    def _soles_candidates(self, order):
        """Quién podría aprobar (sin exclusiones, sin asignar todavía)."""
        self.ensure_one()
        Users = self.env["res.users"]
        if self.approver_type == "users":
            users = self.approver_ids
        elif self.approver_type == "group":
            users = self.approver_group_id.users
        elif self.approver_type == "manager":
            users = self._soles_resolve_manager(order.user_id, self.manager_levels, order.company_id)
        elif self.approver_type == "team_leader":
            users = order.team_id.user_id
        elif self.approver_type == "approval_team":
            users = self.approval_team_id._soles_available_users().user_id
        else:
            users = Users
        return _active_internal(users)

    def _soles_describe(self):
        self.ensure_one()
        label = dict(APPROVER_TYPES)[self.approver_type]
        if self.approver_type == "approval_team":
            dist = dict(self.approval_team_id._fields["distribution"].selection)[self.approval_team_id.distribution]
            return f"{label}: {self.approval_team_id.name} ({dist})"
        if self.approver_type == "manager":
            return label if self.manager_levels == 1 else _("%(l)s · %(n)s niveles arriba",
                                                              l=label, n=self.manager_levels)
        return label


# ======================================================================
# Solicitudes
# ======================================================================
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
    can_reassign = fields.Boolean(compute="_compute_current_step")
    decision_comment = fields.Text("Comentario de la decisión", readonly=True)

    # --- tiempos ---
    date_sent = fields.Datetime("Enviada", readonly=True, index=True)
    date_decided = fields.Datetime("Decidida", readonly=True)
    duration_hours = fields.Float("Horas (calendario)", digits=(16, 2), readonly=True, aggregator="avg")
    duration_work_hours = fields.Float("Horas laborales", digits=(16, 2), readonly=True, aggregator="avg")
    round_number = fields.Integer("Ronda", readonly=True,
                                  help="1 = primera solicitud de la cotización; 2 = reenviada tras rechazo o cambios...")
    cycle_hours = fields.Float("Ciclo cotización (h calendario)", digits=(16, 2), readonly=True,
                               help="Desde la primera solicitud de la cotización hasta que quedó liberada.")
    cycle_work_hours = fields.Float("Ciclo cotización (h laborales)", digits=(16, 2), readonly=True)
    reassign_count = fields.Integer("Reasignaciones", compute="_compute_step_stats", store=True)
    timed_out = fields.Boolean("Venció algún paso", compute="_compute_step_stats", store=True)

    @api.depends("step_ids.reassign_count", "step_ids.timed_out")
    def _compute_step_stats(self):
        for req in self:
            req.reassign_count = sum(req.step_ids.mapped("reassign_count"))
            req.timed_out = any(req.step_ids.mapped("timed_out"))

    @api.depends("step_ids.state", "step_ids.approver_ids", "state")
    @api.depends_context("uid")
    def _compute_current_step(self):
        user = self.env.user
        is_manager = user.has_group("soles_pricing.group_soles_pricing_manager")
        for req in self:
            step = req.step_ids.filtered(lambda s: s.state == "current")[:1]
            req.current_step_id = step
            req.current_approver_ids = step.approver_ids
            is_own = user in (req.requester_id | req.requested_by_id | req.order_id.user_id)
            req.can_decide = bool(req.state == "pending" and step and not is_own and (
                user in step.approver_ids or is_manager))
            req.can_reassign = bool(req.state == "pending" and step and (
                is_manager or (step.approval_team_id and step.approval_team_id.leader_id == user)))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", _("Nueva")) == _("Nueva"):
                vals["name"] = self.env["ir.sequence"].next_by_code("soles.approval.request") or _("Nueva")
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Plan de pasos
    # ------------------------------------------------------------------
    @api.model
    def _soles_excluded_users(self, order):
        """Nunca aprueba el vendedor ni quien envía la solicitud."""
        return order.user_id | self.env.user

    @api.model
    def _soles_plan_steps(self, order):
        """Pasos que tendrá la solicitud (vista previa y validación antes de enviar).

        :return: lista de dicts {name, rule, approvers (vista previa), mode, description}
        :raise UserError: si un paso está configurado para detener el envío y no tiene a quién enviar.
        """
        lines = order.order_line.filtered("soles_out_of_range")
        excess = max(lines.mapped("soles_excess") or [0.0])
        excluded = self._soles_excluded_users(order)
        rules = self.env["soles.approval.rule"].sudo().search([]).filtered(
            lambda r: r._soles_applies(order, excess))
        plan = []
        for rule in rules:
            approvers = rule._soles_candidates(order) - excluded
            description = rule._soles_describe()
            if not approvers:
                if rule.on_empty == "block":
                    raise UserError(_(
                        "El paso '%(step)s' (%(desc)s) no tiene a quién enviar la solicitud "
                        "(sin aprobador registrado, es el mismo vendedor o nadie está disponible). "
                        "Revisa la Matriz de aprobación.", step=rule.name, desc=description))
                if rule.on_empty == "fallback":
                    approvers = _active_internal(rule.fallback_user_ids) - excluded
                    description = _("%s → respaldo", description)
                if not approvers:
                    continue
            plan.append({"name": rule.name, "rule": rule, "approvers": approvers,
                         "mode": rule.approval_mode, "description": description})
        if not plan:
            fallback = _active_internal(self.env.ref("sales_team.group_sale_manager").users.filtered(
                lambda u: order.company_id in u.company_ids)) - excluded
            if fallback:
                plan.append({"name": _("Gerencia de ventas (sin matriz configurada)"),
                             "rule": self.env["soles.approval.rule"], "approvers": fallback,
                             "mode": "any", "description": _("Grupo Ventas / Administrador")})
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
        previous = self.sudo().search([("order_id", "=", order.id), ("state", "!=", "cancel")])
        steps = [(0, 0, {
            "sequence": i, "rule_id": p["rule"].id or False, "name": p["name"],
            "description": p["description"],
            "approver_ids": [(6, 0, p["approvers"].ids)] if not p["rule"] else False,
            "approval_mode": p["mode"],
            "approval_team_id": p["rule"].approval_team_id.id if p["rule"].approver_type == "approval_team" else False,
        }) for i, p in enumerate(plan, start=1)]
        request = self.sudo().create({
            "order_id": order.id,
            "requested_by_id": self.env.user.id,
            "justification": justification,
            "requester_id": order.user_id.id or self.env.user.id,
            "team_id": order.team_id.id,
            "max_excess": excess,
            "signature": order._soles_approval_signature(),
            "date_sent": fields.Datetime.now(),
            "round_number": len(previous) + 1,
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
        body = _("Descuento fuera de rango: %(detail)s. Se envió a aprobación: %(req)s",
                 detail=request._soles_excess_text(), req=request.name)
        if justification:
            body += Markup("<br/>") + _("Justificación: %s", justification)
        order.message_post(body=body)
        request._soles_advance()
        return request

    # ------------------------------------------------------------------
    # Avance de pasos
    # ------------------------------------------------------------------
    def _soles_already_approved_users(self):
        self.ensure_one()
        done = self.step_ids.filtered(lambda s: s.state == "approved")
        return done.decision_ids | done.decided_by_id

    def _soles_resolve_step_approvers(self, step):
        """Aprobadores reales del paso al momento de iniciarlo (aquí se reparte la carga)."""
        self.ensure_one()
        order = self.order_id
        excluded = self._soles_excluded_users_for_request()
        already = self._soles_already_approved_users()
        rule = step.rule_id
        if not rule:
            return step.approver_ids - excluded, False
        if rule.approver_type == "approval_team":
            users = rule.approval_team_id._soles_pick(excluded | already)
            if not users and rule.approval_team_id._soles_available_users(excluded) and already:
                return self.env["res.users"], "duplicate"
        else:
            candidates = rule._soles_candidates(order) - excluded
            if candidates and not (candidates - already):
                return self.env["res.users"], "duplicate"
            users = candidates - already
        if not users and rule.on_empty == "fallback":
            users = _active_internal(rule.fallback_user_ids) - excluded - already
        return users, False if users else "empty"

    def _soles_excluded_users_for_request(self):
        self.ensure_one()
        return self.requester_id | self.requested_by_id | self.order_id.user_id

    def _soles_advance(self):
        """Inicia el siguiente paso en espera; si no hay más, la solicitud queda aprobada."""
        for req in self:
            while True:
                step = req.step_ids.filtered(lambda s: s.state == "waiting").sorted("sequence")[:1]
                if not step:
                    req._soles_finish("approved")
                    break
                users, reason = req._soles_resolve_step_approvers(step)
                if not users:
                    note = _("ya aprobó la misma persona en un paso anterior") if reason == "duplicate" \
                        else _("no hubo a quién asignarlo")
                    step._soles_close("skipped", comment=note)
                    req.message_post(body=_("Paso %(s)s omitido: %(n)s.", s=step.name, n=note))
                    continue
                req._soles_start_step(step, users)
                break

    def _soles_start_step(self, step, users):
        self.ensure_one()
        engine = self.env["soles.pricing.engine"]
        now = fields.Datetime.now()
        deadline = False
        if step.rule_id.timeout_hours:
            deadline = engine._soles_deadline(now, step.rule_id.timeout_hours)
        step.write({
            "state": "current", "approver_ids": [(6, 0, users.ids)], "date_start": now,
            "deadline": deadline, "timeout_action": step.rule_id.timeout_action if deadline else False,
        })
        self._soles_notify_approvers(step, users)

    def _soles_notify_approvers(self, step, users, reminder=False):
        self.ensure_one()
        activity_type = self.env.ref("soles_pricing.mail_activity_soles_discount_approval",
                                     raise_if_not_found=False)
        prefix = _("Recordatorio: ") if reminder else ""
        for user in users:
            self.order_id.sudo().activity_schedule(
                activity_type_id=activity_type.id if activity_type else False,
                summary=prefix + _("Aprobar descuento %s", self.name),
                note=_("Cotización %(order)s (%(partner)s): %(detail)s. Paso: %(step)s. Justificación: %(why)s",
                       order=self.order_id.name, partner=self.partner_id.name, detail=self._soles_excess_text(),
                       step=step.name, why=self.justification or "-"),
                user_id=user.id,
                date_deadline=fields.Date.context_today(self.with_context(tz=user.tz or self.env.context.get("tz"))),
            )
        if users.partner_id:
            self.order_id.sudo().message_post(
                body=prefix + _("Se requiere su aprobación de descuento (%(req)s · %(step)s).",
                                req=self.name, step=step.name),
                partner_ids=users.partner_id.ids, subtype_xmlid="mail.mt_note")

    def _soles_excess_text(self):
        """Ej. 'la línea pide 10.00% con tope de 3.00% (+7.00 puntos)'."""
        self.ensure_one()
        worst = self.line_ids.sorted(lambda l: l.excess, reverse=True)[:1]
        if not worst:
            return ""
        text = _("pide %(req)s%% con tope de %(max)s%% (+%(pts)s puntos)",
                 req=f"{worst.requested_equiv_discount:.2f}", max=f"{worst.max_equiv_discount:.2f}",
                 pts=f"{worst.excess:.2f}")
        if len(self.line_ids) > 1:
            return _("%(n)s líneas exceden su tope; la mayor %(t)s", n=len(self.line_ids), t=text)
        return _("la línea %s", text)

    def _soles_close_activities(self, feedback, users=None):
        activity_type = self.env.ref("soles_pricing.mail_activity_soles_discount_approval",
                                     raise_if_not_found=False)
        for req in self:
            activities = req.order_id.sudo().activity_ids.filtered(
                lambda a: activity_type and a.activity_type_id == activity_type
                and req.name in (a.summary or "") and (users is None or a.user_id in users))
            if activities:
                activities.action_feedback(feedback=feedback)

    def _soles_finish(self, state, comment=False):
        self.ensure_one()
        engine = self.env["soles.pricing.engine"]
        now = fields.Datetime.now()
        cal, work = engine._soles_hours_between(self.date_sent or self.create_date, now)
        vals = {"state": state, "date_decided": now, "duration_hours": cal, "duration_work_hours": work}
        if comment:
            vals["decision_comment"] = comment
        if state == "approved":
            first = self.sudo().search([("order_id", "=", self.order_id.id), ("state", "!=", "cancel")],
                                       order="date_sent asc, id asc", limit=1)
            start = first.date_sent or first.create_date
            vals["cycle_hours"], vals["cycle_work_hours"] = engine._soles_hours_between(start, now)
        self.write(vals)
        if state == "approved":
            self.order_id._soles_on_request_approved(self)
        elif state == "rejected":
            self.order_id._soles_on_request_rejected(self)

    # ------------------------------------------------------------------
    # Decisión
    # ------------------------------------------------------------------
    def _soles_check_can_decide(self):
        for req in self:
            if req.state != "pending":
                raise UserError(_("La solicitud %s ya no está pendiente.", req.name))
            if self.env.user in req._soles_excluded_users_for_request():
                raise AccessError(_("No puedes aprobar ni rechazar el descuento de tu propia cotización (%s).",
                                    req.name))
            if not req.can_decide:
                raise AccessError(_("No eres aprobador del paso actual de %s.", req.name))

    def action_approve(self, comment=False):
        self._soles_check_can_decide()
        user = self.env.user
        for req in self.sudo():
            step = req.current_step_id
            step.write({"decision_ids": [(4, user.id)]})
            if step.approval_mode == "all" and (step.approver_ids - step.decision_ids):
                req._soles_close_activities(_("Aprobado por %s", user.name), users=user)
                req.message_post(body=_("%(user)s aprobó el paso %(step)s. Faltan aprobadores.",
                                        user=user.name, step=step.name))
                continue
            step._soles_close("approved", decided_by=user, comment=comment)
            req._soles_close_activities(_("Aprobado por %s", user.name))
            if req.step_ids.filtered(lambda s: s.state == "waiting"):
                req.message_post(body=_("Paso %s aprobado. Pasa al siguiente nivel.", step.name))
            req.decision_comment = comment
            req._soles_advance()
        return True

    def action_reject(self, comment=False):
        if not comment:
            raise UserError(_("Indica el motivo del rechazo."))
        self._soles_check_can_decide()
        user = self.env.user
        for req in self.sudo():
            step = req.current_step_id
            step._soles_close("rejected", decided_by=user, comment=comment)
            req.step_ids.filtered(lambda s: s.state == "waiting").write({"state": "skipped"})
            req._soles_close_activities(_("Rechazado por %s", user.name))
            req._soles_finish("rejected", comment)
        return True

    def action_cancel(self):
        for req in self.sudo().filtered(lambda r: r.state == "pending"):
            for step in req.step_ids.filtered(lambda s: s.state == "current"):
                step._soles_close("skipped", comment=_("Solicitud cancelada"))
            req.step_ids.filtered(lambda s: s.state == "waiting").write({"state": "skipped"})
            req._soles_close_activities(_("Solicitud cancelada"))
            req._soles_finish("cancel")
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
    # Reasignación y tiempo límite
    # ------------------------------------------------------------------
    def action_open_reassign(self):
        self.ensure_one()
        if not self.can_reassign:
            raise AccessError(_("Solo el líder del equipo o un administrador puede reasignar."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Reasignar aprobación"),
            "res_model": "soles.approval.reassign.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id},
        }

    def _soles_reassign(self, new_users, reason, automatic=False):
        self.ensure_one()
        step = self.current_step_id
        if not step or not new_users:
            return False
        excluded = self._soles_excluded_users_for_request()
        new_users = new_users - excluded
        if not new_users:
            raise UserError(_("No se puede asignar la aprobación al vendedor de la cotización."))
        old = step.approver_ids
        self._soles_close_activities(_("Reasignada: %s", reason), users=old - new_users)
        step.sudo().write({
            "approver_ids": [(6, 0, new_users.ids)],
            "reassign_count": step.reassign_count + 1,
        })
        self._soles_notify_approvers(step, new_users - old)
        self.message_post(body=_("Paso %(s)s reasignado de %(o)s a %(n)s. Motivo: %(r)s",
                                 s=step.name, o=", ".join(old.mapped("name")) or "-",
                                 n=", ".join(new_users.mapped("name")), r=reason))
        return True

    @api.model
    def _cron_soles_approval_timeouts(self):
        """Revisa pasos vencidos y aplica la acción configurada."""
        now = fields.Datetime.now()
        steps = self.env["soles.approval.step"].sudo().search([
            ("state", "=", "current"), ("deadline", "!=", False), ("deadline", "<=", now),
            ("timeout_handled", "=", False)])
        for step in steps:
            req = step.request_id
            step.write({"timed_out": True, "timeout_handled": True})
            action = step.timeout_action or "remind"
            if action == "reassign" and step.approval_team_id:
                excluded = req._soles_excluded_users_for_request() | step.approver_ids \
                    | req._soles_already_approved_users()
                new_users = step.approval_team_id._soles_pick(excluded)
                if new_users:
                    req._soles_reassign(new_users, _("venció el tiempo límite"), automatic=True)
                    continue
            if action == "escalate" and req.step_ids.filtered(lambda s: s.state == "waiting"):
                step._soles_close("skipped", comment=_("Venció el tiempo límite; se escaló"))
                req._soles_close_activities(_("Escalada por tiempo"))
                req.message_post(body=_("Paso %s venció; se escala al siguiente nivel.", step.name))
                req._soles_advance()
                continue
            req._soles_notify_approvers(step, step.approver_ids, reminder=True)
            req.message_post(body=_("Paso %s venció su tiempo límite; se envió recordatorio.", step.name))

    # ------------------------------------------------------------------
    # API externa
    # ------------------------------------------------------------------
    def api_approve(self, comment=False):
        """Aprueba el paso actual (el usuario de la API debe ser aprobador)."""
        return self.action_approve(comment)

    def api_reject(self, comment):
        """Rechaza la solicitud. `comment` es obligatorio."""
        return self.action_reject(comment)

    def api_reassign(self, user_ids, reason=False):
        """Reasigna el paso actual (líder del equipo o administrador)."""
        self.ensure_one()
        if not self.can_reassign:
            raise AccessError(_("Solo el líder del equipo o un administrador puede reasignar."))
        return self._soles_reassign(self.env["res.users"].browse(user_ids), reason or _("vía API"))

    @api.model
    def api_pending_for_me(self):
        """Solicitudes pendientes en las que el usuario actual es aprobador del paso actual."""
        reqs = self.search([("state", "=", "pending")]).filtered("can_decide")
        return [{
            "id": r.id, "name": r.name, "order_id": r.order_id.id, "order": r.order_id.name,
            "partner": r.partner_id.name, "requester": r.requester_id.name,
            "max_excess": r.max_excess, "step": r.current_step_id.name,
            "assigned_to": r.current_approver_ids.mapped("name"),
            "date_sent": fields.Datetime.to_string(r.date_sent),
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
    description = fields.Char("Quién aprueba")
    rule_id = fields.Many2one("soles.approval.rule", string="Regla")
    approval_team_id = fields.Many2one("soles.approval.team", string="Equipo de aprobación")
    approver_ids = fields.Many2many("res.users", "soles_approval_step_user_rel", "step_id", "user_id",
                                    string="Asignado a")
    approval_mode = fields.Selection([("any", "Uno"), ("all", "Todos")], default="any")
    decision_ids = fields.Many2many("res.users", "soles_approval_step_decision_rel", "step_id",
                                    "user_id", string="Ya aprobaron")
    state = fields.Selection([
        ("waiting", "En espera"),
        ("current", "En curso"),
        ("approved", "Aprobado"),
        ("rejected", "Rechazado"),
        ("skipped", "Omitido"),
    ], default="waiting", required=True, index=True)
    decided_by_id = fields.Many2one("res.users", string="Decidió")
    decided_date = fields.Datetime("Fecha decisión")
    comment = fields.Text("Comentario")
    # --- tiempos ---
    date_start = fields.Datetime("Inicio")
    deadline = fields.Datetime("Vence")
    timeout_action = fields.Selection(TIMEOUT_ACTIONS, string="Al vencer")
    timeout_handled = fields.Boolean()
    timed_out = fields.Boolean("Venció")
    reassign_count = fields.Integer("Reasignaciones")
    duration_hours = fields.Float("Horas (calendario)", digits=(16, 2), aggregator="avg")
    duration_work_hours = fields.Float("Horas laborales", digits=(16, 2), aggregator="avg")

    def _soles_close(self, state, decided_by=None, comment=False):
        engine = self.env["soles.pricing.engine"]
        now = fields.Datetime.now()
        for step in self:
            vals = {"state": state, "decided_date": now, "comment": comment}
            if decided_by:
                vals["decided_by_id"] = decided_by.id
            if step.date_start:
                vals["duration_hours"], vals["duration_work_hours"] = engine._soles_hours_between(
                    step.date_start, now)
            step.write(vals)
