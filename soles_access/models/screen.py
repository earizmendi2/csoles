"""Qué ve cada rol en pantalla: botones, engrane, imprimir, exportar, importar.

Los permisos suman: si alguno de los roles del usuario permite algo, lo tiene.
Los complementos nunca ocultan; solo devuelven lo que el rol principal oculta.
"""
import functools

from lxml import etree

from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError

CAPABILITIES = [
    ("export", "Exportar"),
    ("import", "Importar"),
    ("print", "Imprimir"),
    ("actions", "Usar las acciones del engrane"),
    ("archive", "Archivar y desarchivar"),
    ("duplicate", "Duplicar"),
    ("cog", "Ver el engrane"),
]
# Lo que el navegador llama por su nombre y corresponde a una capacidad.
RPC_CAPABILITY = {
    "action_archive": "archive", "action_unarchive": "archive", "toggle_active": "archive",
    "copy": "duplicate",
}
EXPORT_GROUP = "base.group_allow_export"


class SolesAccessElement(models.Model):
    _name = "soles.access.element"
    _description = "Botón, acción o reporte de una pantalla"
    _order = "model_id, kind desc, name"

    model_id = fields.Many2one("ir.model", "Pantalla", required=True, ondelete="cascade", index=True)
    model = fields.Char(related="model_id.model", store=True, index=True)
    kind = fields.Selection(
        [("button", "Botón"), ("action", "Acción del engrane"), ("report", "Imprimir")],
        "Tipo", required=True)
    button_type = fields.Selection([("object", "Método"), ("action", "Acción")])
    technical = fields.Char("Nombre técnico", required=True)
    name = fields.Char("Texto en pantalla", required=True)
    active = fields.Boolean(default=True)

    _sql_constraints = [(
        "element_uniq", "unique(model_id, kind, button_type, technical)",
        "El elemento ya está en el catálogo.")]

    @api.model
    def _walk_buttons(self, node, model_name):
        """Botones de la vista con el modelo al que pertenecen (también en sublistas)."""
        for child in node.iterchildren(tag=etree.Element):
            if child.tag == "field":
                field = model_name in self.env and self.env[model_name]._fields.get(child.get("name"))
                if field and field.relational and len(child):
                    yield from self._walk_buttons(child, field.comodel_name)
                    continue
            if child.tag in ("button", "a") and child.get("name") \
                    and child.get("type") in ("object", "action"):
                yield child, model_name
            yield from self._walk_buttons(child, model_name)

    @api.model
    def _scan(self, model_name):
        """Actualiza el catálogo de una pantalla. Un método con varios botones es un solo elemento."""
        if model_name not in self.env:
            return self.browse()
        model = self.env["ir.model"]._get(model_name)
        found = {}
        views = self.env["ir.ui.view"].sudo().search([
            ("model", "=", model_name), ("type", "in", ("form", "list", "kanban")),
            ("mode", "=", "primary")])
        for view in views:
            try:
                arch = etree.fromstring(view.get_combined_arch())
            except Exception:  # una vista rota no debe impedir configurar las demás
                continue
            for node, node_model in self._walk_buttons(arch, model_name):
                if node_model != model_name:
                    continue
                label = node.get("string") or " ".join("".join(node.itertext()).split())
                if not label:
                    label = node.get("title") or node.get("help") or ""
                    inner = node.find(".//field")
                    if not label and inner is not None:
                        label = inner.get("string") or ""
                        field = self.env[model_name]._fields.get(inner.get("name"))
                        if not label and field:
                            label = field._description_string(self.env) or ""
                key = ("button", node.get("type"), node.get("name"))
                found.setdefault(key, [])
                if label and label not in found[key]:
                    found[key].append(label)
        bindings = self.env["ir.actions.actions"].sudo()._get_bindings(model_name)
        for binding, kind in (("action", "action"), ("report", "report")):
            for action in bindings.get(binding, ()):
                found[(kind, False, str(action["id"]))] = [action["name"]]
        catalog = self.sudo().with_context(active_test=False).search([("model_id", "=", model.id)])
        by_key = {(e.kind, e.button_type, e.technical): e for e in catalog}
        for key, labels in found.items():
            name = " / ".join(labels[:4]) or key[2]
            if key in by_key:
                element = by_key.pop(key)
                if element.name != name or not element.active:
                    element.write({"name": name, "active": True})
            else:
                self.sudo().create({
                    "model_id": model.id, "kind": key[0], "button_type": key[1],
                    "technical": key[2], "name": name})
        gone = self.browse([e.id for e in by_key.values()]).sudo()
        gone.filtered("active").write({"active": False})
        return self.sudo().search([("model_id", "=", model.id)])


class SolesAccessScreen(models.Model):
    _name = "soles.access.screen"
    _description = "Pantalla de un rol"
    _order = "role_id, model_id"
    _rec_name = "model_id"

    role_id = fields.Many2one("soles.access.role", "Rol", required=True, ondelete="cascade", index=True)
    is_extra = fields.Boolean(related="role_id.is_extra")
    model_id = fields.Many2one(
        "ir.model", "Pantalla", required=True, ondelete="cascade",
        domain=[("transient", "=", False)])
    model = fields.Char(related="model_id.model")
    deny_export = fields.Boolean("Sin exportar")
    deny_import = fields.Boolean("Sin importar")
    deny_print = fields.Boolean("Sin imprimir")
    deny_actions = fields.Boolean("Sin acciones del engrane")
    deny_archive = fields.Boolean("Sin archivar")
    deny_duplicate = fields.Boolean("Sin duplicar")
    deny_cog = fields.Boolean("Sin engrane")
    line_ids = fields.One2many("soles.access.screen.line", "screen_id", "Botones, acciones y reportes")
    summary = fields.Char("Qué oculta", compute="_compute_summary")

    _sql_constraints = [(
        "screen_uniq", "unique(role_id, model_id)", "El rol ya tiene configurada esta pantalla.")]

    @api.depends("line_ids.hidden", *[f"deny_{c}" for c, _l in CAPABILITIES])
    def _compute_summary(self):
        for rec in self:
            parts = [self._fields[f"deny_{c}"].string for c, _l in CAPABILITIES if rec[f"deny_{c}"]]
            parts += rec.line_ids.filtered("hidden").element_id.mapped("name")
            rec.summary = ", ".join(parts) or False

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records.action_refresh()
        self.env.registry.clear_cache()
        return records

    def write(self, vals):
        before = {rec.id: rec.summary for rec in self}
        res = super().write(vals)
        self.env.registry.clear_cache()
        for rec in self:
            if before[rec.id] != rec.summary:
                self.env["soles.access.log"]._add("config", _(
                    "Pantalla «%(s)s» del rol «%(r)s». Oculta: %(d)s", s=rec.model_id.name,
                    r=rec.role_id.name, d=rec.summary or _("nada")))
        return res

    def unlink(self):
        for rec in self:
            self.env["soles.access.log"]._add("config", _(
                "Se quitó la configuración de «%(s)s» del rol «%(r)s».",
                s=rec.model_id.name, r=rec.role_id.name))
        res = super().unlink()
        self.env.registry.clear_cache()
        return res

    def action_refresh(self):
        """Busca botones, acciones y reportes nuevos. Conserva lo ya configurado."""
        self.env["res.users"]._soles_require_manager()
        for rec in self:
            elements = self.env["soles.access.element"]._scan(rec.model_id.model)
            rec.line_ids.filtered(lambda l: not l.element_id.active and not l.hidden).unlink()
            new = elements - rec.line_ids.element_id
            self.env["soles.access.screen.line"].create(
                [{"screen_id": rec.id, "element_id": e.id} for e in new])
        return True

    # ------------------------------------------------------------------ cálculo
    @api.model
    def _profile(self, user=None):
        """Lo que aplica al usuario, o None si no está controlado por rol."""
        uid = user.id if user else self.env.uid
        if not uid or uid == api.SUPERUSER_ID:
            return None
        return self._profile_cached(uid, fields.Date.today())

    @api.model
    @tools.ormcache("uid", "day")
    def _profile_cached(self, uid, day):
        user = self.env["res.users"].sudo().browse(uid)
        if not user.soles_managed:
            return None
        return self._profile_from_roles(user._soles_enabled_roles())

    @api.model
    def _profile_from_roles(self, roles):
        roles = roles.sudo()
        main = roles.filtered(lambda r: not r.is_extra)
        if not main:
            main = roles.search([("code", "=", "basico")], limit=1)
        extra = roles.filtered("is_extra")
        general = {
            cap: any(role[f"can_{cap}"] for role in main | extra) for cap, _l in CAPABILITIES}
        denied, hidden = {}, {}
        for model in main.screen_ids.mapped("model"):
            configs = [role.screen_ids.filtered(lambda s: s.model == model) for role in main]
            blocked = {
                cap for cap, _l in CAPABILITIES
                if not any(role[f"can_{cap}"] for role in extra)
                and all(not role[f"can_{cap}"] or config[f"deny_{cap}"]
                        for role, config in zip(main, configs))}
            if blocked:
                denied[model] = frozenset(blocked)
            shown = {
                line.element_id.id for line in extra.screen_ids.filtered(
                    lambda s: s.model == model).line_ids if line.hidden}
            by_role = [
                {line.element_id.id: line for line in config.line_ids if line.hidden}
                for config in configs]
            for element_id in functools.reduce(
                    lambda a, b: a & b, [set(lines) for lines in by_role]) - shown:
                line = by_role[0][element_id]
                element = line.element_id
                key = (element.kind, element.button_type or False, element.technical)
                # Se bloquea en el servidor solo si todos sus roles lo bloquean.
                hidden.setdefault(model, {})[key] = all(x[element_id].block for x in by_role)
        return {"general": general, "denied": denied, "hidden": hidden}

    @api.model
    def _can(self, capability, model_name=None, profile=None):
        profile = profile or self._profile()
        if profile is None:
            return True
        return profile["general"][capability] and \
            capability not in profile["denied"].get(model_name, ())

    @api.model
    def _hidden(self, model_name, kind, technical, button_type=False):
        """None si se ve; True si además está bloqueado en el servidor; False si solo se oculta."""
        profile = self._profile()
        if profile is None:
            return None
        return profile["hidden"].get(model_name, {}).get((kind, button_type, str(technical)))

    @api.model
    def _deny(self, what, model_name=None):
        if model_name:
            what = _("%(w)s en %(m)s", w=what,
                     m=self.env["soles.access.tools"]._model_label(model_name))
        self.env["soles.access.log"]._add_blocked(what)
        raise AccessError(_(
            "Tu rol no permite: %s.\n\nSi lo necesitas para tu trabajo, solicítalo a TI.", what))

    @api.model
    def _require(self, capability, model_name=None):
        if not self._can(capability, model_name):
            self._deny(dict(CAPABILITIES)[capability], model_name)

    @api.model
    def _check_rpc(self, model_name, method):
        """Se llama por cada petición externa: navegador, XML-RPC y JSON-RPC."""
        profile = self._profile()
        if profile is None:
            return
        capability = RPC_CAPABILITY.get(method)
        if capability and not self._can(capability, model_name, profile):
            self._require(capability, model_name)
        if profile["hidden"].get(model_name, {}).get(("button", "object", method)):
            element = self.env["soles.access.element"].sudo().search([
                ("model", "=", model_name), ("kind", "=", "button"),
                ("button_type", "=", "object"), ("technical", "=", method)], limit=1)
            self._deny(element.name or method, model_name)

    @api.model
    def _check_action(self, action):
        """Acciones y reportes: botones de tipo acción, engrane e imprimir."""
        profile = self._profile()
        if profile is None or not action:
            return
        action = action.sudo()
        technical = str(action.id)
        for model_name, elements in profile["hidden"].items():
            for (kind, button_type, name), block in elements.items():
                if block and name == technical and (kind != "button" or button_type == "action"):
                    self._deny(action.name, model_name)
        bound = action.binding_model_id.model
        if bound and action.binding_type == "action":
            self._require("actions", bound)

    @api.model
    def action_open_config(self, model_name):
        """Entrada del engrane: configurar la pantalla que se está viendo."""
        self.env["res.users"]._soles_require_manager()
        model = self.env["ir.model"]._get(model_name)
        if not model or model.transient or self.env[model_name]._abstract:
            raise UserError(_("Esta pantalla no se puede configurar."))
        return {
            "type": "ir.actions.act_window", "name": _("Configurar por rol"),
            "res_model": "soles.access.screen.open", "view_mode": "form",
            "views": [(False, "form")], "target": "new",
            "context": {"default_model_id": model.id},
        }


class SolesAccessScreenLine(models.Model):
    _name = "soles.access.screen.line"
    _description = "Elemento de una pantalla"
    _order = "kind desc, name"

    screen_id = fields.Many2one("soles.access.screen", required=True, ondelete="cascade", index=True)
    element_id = fields.Many2one(
        "soles.access.element", "Elemento", required=True, ondelete="cascade", readonly=True)
    kind = fields.Selection(related="element_id.kind", store=True)
    name = fields.Char(related="element_id.name", store=True)
    technical = fields.Char(related="element_id.technical")
    hidden = fields.Boolean("Ocultar")
    block = fields.Boolean(
        "Bloquear también en el servidor", default=True,
        help="Impide ejecutarlo por API u otra vía. Apágalo si otro proceso del usuario lo necesita.")

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        self.env.registry.clear_cache()
        return res

    def write(self, vals):
        res = super().write(vals)
        self.env.registry.clear_cache()
        return res

    def unlink(self):
        res = super().unlink()
        self.env.registry.clear_cache()
        return res
