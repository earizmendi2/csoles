from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .access_tools import MODE, OPERATIONS
from .profile import QUICK, SCOPES


class SolesAccessException(models.Model):
    """Un permiso distinto para una sola persona, sin cambiar su rol."""
    _name = "soles.access.exception"
    _description = "Excepción de un usuario"
    _order = "is_current desc, id desc"
    _rec_name = "what"

    user_id = fields.Many2one(
        "res.users", "Usuario", required=True, ondelete="cascade", index=True,
        domain=[("soles_role_id", "!=", False)])
    role_id = fields.Many2one(related="user_id.soles_role_id")
    target = fields.Selection([
        ("element", "Un botón, acción o reporte"),
        ("operation", "Ver, crear, editar o borrar"),
        ("scope", "Qué registros ve"),
        ("quick", "Exportar, imprimir y otros rápidos"),
        ("module", "Un módulo completo"),
    ], "Qué cambia", required=True, default="element")
    model_id = fields.Many2one(
        "ir.model", "Pantalla", ondelete="cascade", domain=[("transient", "=", False)])
    model = fields.Char(related="model_id.model")
    element_id = fields.Many2one(
        "soles.access.element", "Botón, acción o reporte", ondelete="cascade",
        domain="[('model_id', '=', model_id)]")
    operation = fields.Selection(OPERATIONS, "Operación")
    quick = fields.Selection(QUICK, "Permiso rápido")
    scope = fields.Selection(SCOPES, "Qué registros ve")
    owner_ids = fields.Many2many(
        "soles.access.owner", string="Es suyo si aparece como", domain="[('model_id', '=', model_id)]",
        help="Vacío: el mismo dato que usa su rol.")
    menu_id = fields.Many2one(
        "ir.ui.menu", "Módulo", ondelete="cascade", domain=[("parent_id", "=", False)],
        context={"ir.ui.menu.full_list": True})
    level_ids = fields.Many2many("res.groups", compute="_compute_level_ids")
    group_id = fields.Many2one(
        "res.groups", "Nivel", ondelete="set null", domain="[('id', 'in', level_ids)]")
    mode = fields.Selection(MODE, "Permiso", default="allow", required=True)
    reason = fields.Char("Motivo", required=True)
    date_to = fields.Date("Termina", help="Vacío: sin fecha. Vale hasta el final de ese día.")
    active = fields.Boolean(default=True)
    is_current = fields.Boolean("Vigente", default=True, readonly=True)
    what = fields.Char("Qué permiso", compute="_compute_what", store=True)
    change = fields.Char("Cambio", compute="_compute_what", store=True)

    @api.depends("menu_id")
    def _compute_level_ids(self):
        for rec in self:
            rec.level_ids = self.env["soles.access.module"]._levels(rec.menu_id)

    @api.depends("target", "model_id", "element_id", "operation", "quick", "scope", "menu_id", "mode")
    def _compute_what(self):
        for rec in self:
            detail = {
                "module": rec.menu_id.sudo().name,
                "operation": dict(OPERATIONS).get(rec.operation),
                "quick": dict(QUICK).get(rec.quick),
                "scope": _("Qué registros ve"),
                "element": rec.element_id.name,
            }.get(rec.target)
            prefix = rec.model_id.sudo().name if rec.target != "module" else _("Módulo")
            if rec.target == "quick" and not rec.model_id:
                prefix = _("Todas las pantallas")
            rec.what = f"{prefix or ''}: {detail or ''}"
            rec.change = dict(SCOPES).get(rec.scope) if rec.target == "scope" else dict(MODE).get(rec.mode)

    @api.onchange("model_id")
    def _onchange_model_id(self):
        if self.model_id:
            self.env["soles.access.element"]._scan(self.model_id.model)
            self.env["soles.access.owner"]._scan(self.model_id.model)
        if self.element_id.model_id != self.model_id:
            self.element_id = False
        self.owner_ids = self.owner_ids.filtered(lambda o: o.model_id == self.model_id)

    @api.onchange("menu_id", "mode")
    def _onchange_menu_id(self):
        Module = self.env["soles.access.module"]
        if self.mode == "deny":
            self.group_id = False
        elif self.group_id not in Module._levels(self.menu_id):
            self.group_id = Module._lowest_level(self.menu_id)

    @api.constrains("target", "model_id", "element_id", "operation", "quick", "scope", "menu_id",
                    "mode", "group_id", "user_id", "owner_ids")
    def _check_complete(self):
        tools_ = self.env["soles.access.tools"]
        needs = {"module": ["menu_id"], "operation": ["model_id", "operation"], "quick": ["quick"],
                 "scope": ["model_id", "scope"], "element": ["model_id", "element_id"]}
        for rec in self:
            for name in needs[rec.target]:
                if not rec[name]:
                    raise ValidationError(_("Falta elegir: %s.", self._fields[name].string))
            if not rec.user_id.sudo().soles_role_id:
                raise ValidationError(_("%s no tiene rol. Asígnale uno antes.", rec.user_id.name))
            if rec.target == "element" and rec.element_id.model_id != rec.model_id:
                raise ValidationError(_("El botón no es de esa pantalla."))
            if rec.target == "module" and rec.mode == "allow":
                tools_._require_can_grant(rec.group_id)
            if rec.target == "operation" and rec.mode == "allow":
                tools_._require_can_grant_access(rec.model, rec.operation)
            if rec.target == "scope" and rec.scope != "all" and not rec.owner_ids:
                config = self.env["soles.access.profile"]._config(rec.user_id.sudo().soles_role_id)
                scope = config["screens"].get(rec.model, {}).get("scope")
                if not scope or not scope[1]:
                    raise ValidationError(_("Falta elegir qué dato dice de quién es el registro."))

    def _is_valid_today(self):
        return self.active and (not self.date_to or self.date_to >= fields.Date.today())

    def _update_current(self):
        for rec in self:
            if rec.is_current != rec._is_valid_today():
                super(SolesAccessException, rec).write({"is_current": rec._is_valid_today()})

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._update_current()
        for rec in records:
            rec.user_id._soles_require_can_change()
            self.env["soles.access.log"]._add("config", _(
                "Excepción. %(w)s: %(c)s. Motivo: %(r)s. Termina: %(d)s", w=rec.what, c=rec.change,
                r=rec.reason, d=rec.date_to or _("sin fecha")), rec.user_id)
        self.env["soles.access.profile"]._changed(users=records.user_id)
        return records

    def write(self, vals):
        users = self.user_id
        res = super().write(vals)
        self._update_current()
        for rec in self:
            rec.user_id._soles_require_can_change()
            self.env["soles.access.log"]._add("config", _(
                "Cambió la excepción. %(w)s: %(c)s. Motivo: %(r)s. Termina: %(d)s", w=rec.what,
                c=rec.change, r=rec.reason, d=rec.date_to or _("sin fecha")), rec.user_id)
        self.env["soles.access.profile"]._changed(users=users | self.user_id)
        return res

    def unlink(self):
        users = self.user_id
        for rec in self:
            self.env["soles.access.log"]._add("config", _("Se borró la excepción. %s", rec.what), rec.user_id)
        res = super().unlink()
        self.env["soles.access.profile"]._changed(users=users)
        return res

    def action_end(self):
        """Termina hoy mismo; queda en el historial."""
        self.write({"active": False})
        return True

    @api.model
    def _expire(self):
        ended = self.sudo().search([("is_current", "=", True), ("date_to", "<", fields.Date.today())])
        for rec in ended:
            self.env["soles.access.log"]._add("config", _("Terminó la excepción. %s", rec.what), rec.user_id)
        ended._update_current()
        if ended:
            self.env["soles.access.profile"]._changed(users=ended.user_id)
