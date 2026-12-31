from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .access_tools import MODE, OPERATIONS
from .profile import QUICK, SCOPES


class SolesAccessScreen(models.Model):
    _name = "soles.access.screen"
    _description = "Pantalla de un rol"
    _order = "role_id, id"
    _rec_name = "model_id"

    role_id = fields.Many2one("soles.access.role", "Rol", required=True, ondelete="cascade", index=True)
    model_id = fields.Many2one(
        "ir.model", "Pantalla", required=True, ondelete="cascade")
    model = fields.Char(related="model_id.model", string="Nombre técnico")
    perm_read = fields.Selection(MODE, "Ver")
    perm_create = fields.Selection(MODE, "Crear")
    perm_write = fields.Selection(MODE, "Editar")
    perm_unlink = fields.Selection(MODE, "Borrar")
    is_readonly = fields.Boolean(
        "Solo consulta", compute="_compute_is_readonly", inverse="_inverse_is_readonly",
        help="Puede ver, y nada más. Los botones que agregue Odoo después nacen ocultos.")
    scope = fields.Selection(
        SCOPES, "Qué registros ve",
        help="Manda sobre el nivel del módulo (propios o todos). La separación por empresa se respeta "
             "siempre. Vacío: según el rol base o las reglas de Odoo.")
    owner_ids = fields.Many2many(
        "soles.access.owner", string="Es suyo si aparece como", domain="[('model_id', '=', model_id)]",
        help="El dato del registro que dice de quién es. Con varios, basta uno.")
    quick_print = fields.Selection(MODE, "Imprimir")
    quick_export = fields.Selection(MODE, "Exportar")
    quick_import = fields.Selection(MODE, "Importar")
    quick_cog = fields.Selection(MODE, "Engrane")
    quick_actions = fields.Selection(MODE, "Acciones del engrane")
    quick_archive = fields.Selection(MODE, "Archivar")
    quick_duplicate = fields.Selection(MODE, "Duplicar")
    line_ids = fields.One2many(
        "soles.access.permission", "screen_id", "Botones, acciones y reportes", copy=True)
    blocked_ids = fields.Many2many(
        "soles.access.element", string="Botones bloqueados", compute="_compute_blocked_ids",
        inverse="_inverse_blocked_ids", domain="[('model_id', '=', model_id)]",
        help="Marca los que no debe usar: se quitan de la pantalla y su método queda bloqueado.")
    allowed_text = fields.Char("Permite", compute="_compute_summary")
    denied_text = fields.Char("Quita", compute="_compute_summary")
    summary = fields.Char("Qué cambia", compute="_compute_summary")

    _sql_constraints = [(
        "screen_uniq", "unique(role_id, model_id)", "El rol ya tiene configurada esta pantalla.")]

    @api.depends("perm_create", "perm_write", "perm_unlink")
    def _compute_is_readonly(self):
        for rec in self:
            rec.is_readonly = {rec.perm_create, rec.perm_write, rec.perm_unlink} == {"deny"}

    @api.onchange("is_readonly")
    def _inverse_is_readonly(self):
        for rec in self:
            now = {rec.perm_create, rec.perm_write, rec.perm_unlink} == {"deny"}
            if rec.is_readonly and not now:
                rec.update({"perm_read": "allow", "perm_create": "deny", "perm_write": "deny",
                            "perm_unlink": "deny"})
            elif now and not rec.is_readonly:
                rec.update({"perm_create": False, "perm_write": False, "perm_unlink": False})

    @api.depends("line_ids.mode", "line_ids.element_id")
    def _compute_blocked_ids(self):
        for rec in self:
            rec.blocked_ids = rec.line_ids.filtered(lambda l: l.mode == "deny").element_id

    def _inverse_blocked_ids(self):
        for rec, wanted in [(rec, rec.blocked_ids) for rec in self]:
            wanted = wanted.filtered(lambda e, rec=rec: e.model_id == rec.model_id)
            allowed = rec.line_ids.filtered(lambda l: l.mode == "allow").element_id - wanted
            rec._set_buttons({**{e: "deny" for e in wanted}, **{e: "allow" for e in allowed}})

    def _set_buttons(self, wanted):
        """Deja exactamente esos botones: {botón: permitir o bloquear}."""
        self.ensure_one()
        current = {line.element_id: line for line in self.line_ids}
        if {element: line.mode for element, line in current.items()} == wanted:
            return
        before = {self.id: self.summary}
        for element, line in current.items():
            if element not in wanted:
                line.unlink()
            elif line.mode != wanted[element]:
                line.mode = wanted[element]
        self.env["soles.access.permission"].create([
            {"screen_id": self.id, "element_id": element.id, "mode": mode}
            for element, mode in wanted.items() if element not in current])
        self._applied(before, self.role_id)

    def _prune(self):
        """Quita las pantallas que se quedaron sin ningún cambio."""
        names = [f"perm_{op}" for op, _l in OPERATIONS] + [f"quick_{cap}" for cap, _l in QUICK]
        self.filtered(lambda s: not s.line_ids and not s.scope and not any(s[n] for n in names)).unlink()

    @api.onchange("model_id")
    def _onchange_model_id(self):
        """Al elegir la pantalla se leen sus botones y datos, para que salgan en las listas."""
        if self.model_id:
            self.env["soles.access.element"]._scan(self.model_id.model)
            self.env["soles.access.owner"]._scan(self.model_id.model)
        self.owner_ids = self.owner_ids.filtered(lambda o: o.model_id == self.model_id)
        self.blocked_ids = self.blocked_ids.filtered(lambda e: e.model_id == self.model_id)

    @api.onchange("scope")
    def _onchange_scope(self):
        if self.scope not in ("team", "own"):
            self.owner_ids = False

    @api.depends("scope", "owner_ids", "line_ids.mode", "line_ids.element_id",
                 *[f"perm_{op}" for op, _l in OPERATIONS], *[f"quick_{cap}" for cap, _l in QUICK])
    def _compute_summary(self):
        names = [f"perm_{op}" for op, _l in OPERATIONS] + [f"quick_{cap}" for cap, _l in QUICK]
        for rec in self:
            text = {}
            for mode, _label in MODE:
                parts = [rec._fields[name].string for name in names if rec[name] == mode]
                parts += rec.line_ids.filtered(lambda l, mode=mode: l.mode == mode).mapped(
                    "element_id.name")
                text[mode] = ", ".join(parts)
            rec.allowed_text, rec.denied_text = text["allow"] or False, text["deny"] or False
            scope = rec.scope and _("Ve: %(s)s%(o)s", s=dict(SCOPES)[rec.scope], o=(
                f" ({', '.join(rec.owner_ids.mapped('name'))})" if rec.owner_ids else ""))
            rec.summary = " · ".join(filter(None, [
                text["allow"] and _("Permite: %s", text["allow"]),
                text["deny"] and _("Quita: %s", text["deny"]), scope])) or False

    @api.constrains("scope", "owner_ids", "model_id")
    def _check_scope(self):
        for rec in self:
            if rec.scope in ("team", "own") and not rec.owner_ids:
                raise ValidationError(_(
                    "En «%s» falta elegir qué dato dice de quién es el registro.", rec.model_id.name))
            if rec.owner_ids.filtered(lambda o: o.model_id != rec.model_id):
                raise ValidationError(_("Hay datos que no son de la pantalla «%s».", rec.model_id.name))

    @api.constrains(*[f"perm_{op}" for op, _l in OPERATIONS])
    def _check_operations(self):
        tools_ = self.env["soles.access.tools"]
        for rec in self:
            for op, _label in OPERATIONS:
                if rec[f"perm_{op}"] == "allow":
                    tools_._require_can_grant_access(rec.model, op)
            if rec.perm_read == "deny" and "allow" in (rec.perm_create, rec.perm_write, rec.perm_unlink):
                raise ValidationError(_("Para crear, editar o borrar en «%s» también debe poder ver.",
                                        rec.model_id.name))

    def _applied(self, before, roles):
        for rec in self:
            if before.get(rec.id) != rec.summary:
                self.env["soles.access.log"]._add("config", _(
                    "Pantalla «%(s)s» del rol «%(r)s». %(d)s", s=rec.model_id.name,
                    r=rec.role_id.name, d=rec.summary or _("Sin cambios sobre el rol base")))
        self.env["soles.access.profile"]._changed(roles=roles)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for model in set(records.mapped("model")):
            self.env["soles.access.element"]._scan(model)
            self.env["soles.access.owner"]._scan(model)
        records._applied({}, records.role_id)
        return records

    def write(self, vals):
        before, roles = {rec.id: rec.summary for rec in self}, self.role_id
        res = super().write(vals)
        self._applied(before, roles | self.role_id)
        return res

    def unlink(self):
        roles = self.role_id
        roles._refresh_lists()
        for rec in self:
            self.env["soles.access.log"]._add("config", _(
                "Se quitó la configuración de «%(s)s» del rol «%(r)s».",
                s=rec.model_id.name, r=rec.role_id.name))
        res = super().unlink()
        roles._refresh_lists()
        self.env["soles.access.profile"]._changed(roles=roles)
        return res

    @api.model
    def action_open_config(self, model_name):
        """Entrada del engrane: configurar la pantalla que se está viendo."""
        self.env["res.users"]._soles_require_manager()
        if not self.env["ir.model"]._get(model_name) or self.env[model_name]._abstract:
            raise UserError(_("Esta pantalla no se puede configurar."))
        self.env["soles.access.element"]._scan(model_name)
        return {
            "type": "ir.actions.act_window", "name": _("Bloquear botones por rol"),
            "res_model": "soles.access.screen.buttons", "view_mode": "form",
            "views": [(False, "form")], "target": "new",
            "context": {"default_model_id": self.env["ir.model"]._get_id(model_name)}}


class SolesAccessPermission(models.Model):
    _name = "soles.access.permission"
    _description = "Permiso de un botón, acción o reporte"
    _order = "screen_id, id"
    _rec_name = "element_id"

    screen_id = fields.Many2one(
        "soles.access.screen", required=True, ondelete="cascade", index=True)
    model_id = fields.Many2one(related="screen_id.model_id")
    element_id = fields.Many2one(
        "soles.access.element", "Botón, acción o reporte", required=True, ondelete="cascade",
        domain="[('model_id', '=', model_id)]")
    kind = fields.Selection(related="element_id.kind")
    technical = fields.Char(related="element_id.technical")
    mode = fields.Selection(MODE, "Permiso", required=True, default="deny")

    _sql_constraints = [("permission_uniq", "unique(screen_id, element_id)", "Ese botón ya está en la lista.")]

    @api.constrains("element_id", "screen_id")
    def _check_element(self):
        for line in self:
            if line.element_id.model_id != line.screen_id.model_id:
                raise ValidationError(_(
                    "«%(e)s» no es de la pantalla «%(s)s».", e=line.element_id.name,
                    s=line.screen_id.model_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.screen_id.role_id._refresh_lists()
        self.env.registry.clear_cache()
        return lines

    def write(self, vals):
        res = super().write(vals)
        self.screen_id.role_id._refresh_lists()
        self.env.registry.clear_cache()
        return res

    def unlink(self):
        roles = self.screen_id.role_id
        res = super().unlink()
        roles._refresh_lists()
        self.env.registry.clear_cache()
        return res
