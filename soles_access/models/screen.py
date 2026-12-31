"""Qué ve cada rol en pantalla: botones, engrane, imprimir, exportar, importar.

Los permisos suman: si alguno de los roles del usuario permite algo, lo tiene.
Los complementos nunca ocultan; solo devuelven lo que el rol principal oculta.
"""
import functools

from lxml import etree

from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError, ValidationError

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
# Lo que nadie puede pedir sobre una pantalla de solo consulta. Los procesos internos sí
# escriben: al confirmar una venta se crea su entrega aunque el vendedor no pueda editarla.
WRITE_METHODS = frozenset({
    "create", "write", "unlink", "web_save", "web_save_multi", "name_create", "load", "copy",
    "action_archive", "action_unarchive", "toggle_active", "web_resequence",
})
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
    is_nav = fields.Boolean(
        "Solo navega", help="Botón de estadística: abre registros relacionados, no ejecuta nada.")
    active = fields.Boolean(default=True)

    _sql_constraints = [(
        "element_uniq", "unique(model_id, kind, button_type, technical)",
        "El elemento ya está en el catálogo.")]

    @api.depends("name", "kind")
    def _compute_display_name(self):
        suffix = {"action": _("acción del engrane"), "report": _("imprimir")}
        for rec in self:
            rec.display_name = f"{rec.name} ({suffix[rec.kind]})" if rec.kind in suffix else rec.name

    def _key(self):
        return (self.kind, self.button_type or False, self.technical)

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
        found, navigates = {}, {}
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
                is_nav = "oe_stat_button" in (node.get("class") or "").split()
                navigates[key] = navigates.get(key, True) and is_nav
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
                nav = navigates.get(key, False)
                if element.name != name or not element.active or element.is_nav != nav:
                    element.write({"name": name, "active": True, "is_nav": nav})
            else:
                self.sudo().create({
                    "model_id": model.id, "kind": key[0], "button_type": key[1],
                    "technical": key[2], "name": name, "is_nav": navigates.get(key, False)})
        gone = self.browse([e.id for e in by_key.values()]).sudo()
        gone.filtered("active").write({"active": False})
        return self.sudo().search([("model_id", "=", model.id)])


class SolesAccessScreen(models.Model):
    _name = "soles.access.screen"
    _description = "Pantalla de un rol"
    _order = "role_id, id"
    _rec_name = "model_id"

    role_id = fields.Many2one("soles.access.role", "Rol", required=True, ondelete="cascade", index=True)
    is_extra = fields.Boolean(related="role_id.is_extra")
    model_id = fields.Many2one(
        "ir.model", "Pantalla", required=True, ondelete="cascade",
        domain=[("transient", "=", False)])
    model = fields.Char(related="model_id.model")
    mode = fields.Selection(
        [("normal", "Según sus permisos"), ("readonly", "Solo consulta")],
        "Acceso", required=True, default="normal",
        help="Solo consulta: puede ver los registros, pero no crear, editar, borrar ni usar "
             "ningún botón, salvo los que se permitan. El rol recibe solo el permiso de lectura.")
    hide_element_ids = fields.Many2many(
        "soles.access.element", "soles_access_screen_hide_rel", "screen_id", "element_id",
        string="Ocultar", help="Botones, acciones y reportes que el rol no verá ni podrá ejecutar.")
    allow_element_ids = fields.Many2many(
        "soles.access.element", "soles_access_screen_allow_rel", "screen_id", "element_id",
        string="Permitir", help="Se muestran siempre, aunque Odoo los reserve a otro grupo.")
    deny_export = fields.Boolean("Sin exportar")
    deny_import = fields.Boolean("Sin importar")
    deny_print = fields.Boolean("Sin imprimir")
    deny_actions = fields.Boolean("Sin acciones del engrane")
    deny_archive = fields.Boolean("Sin archivar")
    deny_duplicate = fields.Boolean("Sin duplicar")
    deny_cog = fields.Boolean("Sin engrane")
    summary = fields.Char("Qué cambia", compute="_compute_summary")

    _sql_constraints = [(
        "screen_uniq", "unique(role_id, model_id)", "El rol ya tiene configurada esta pantalla.")]

    @api.depends("mode", "hide_element_ids", "allow_element_ids",
                 *[f"deny_{c}" for c, _l in CAPABILITIES])
    def _compute_summary(self):
        for rec in self:
            parts = [_("Solo consulta")] if rec.mode == "readonly" else []
            parts += [self._fields[f"deny_{c}"].string for c, _l in CAPABILITIES if rec[f"deny_{c}"]]
            if rec.hide_element_ids:
                parts.append(_("Oculta: %s", ", ".join(rec.hide_element_ids.mapped("name"))))
            if rec.allow_element_ids:
                parts.append(_("Permite: %s", ", ".join(rec.allow_element_ids.mapped("name"))))
            rec.summary = " · ".join(parts) or False

    @api.onchange("model_id")
    def _onchange_model_id(self):
        """Al elegir la pantalla se leen sus botones, para que salgan en la lista."""
        if self.model_id:
            self.env["soles.access.element"]._scan(self.model_id.model)
        self.hide_element_ids = self.hide_element_ids.filtered(lambda e: e.model_id == self.model_id)
        self.allow_element_ids = self.allow_element_ids.filtered(lambda e: e.model_id == self.model_id)

    @api.constrains("hide_element_ids", "allow_element_ids", "model_id")
    def _check_elements(self):
        for rec in self:
            if (rec.hide_element_ids | rec.allow_element_ids).filtered(
                    lambda e: e.model_id != rec.model_id):
                raise ValidationError(_("Hay botones que no son de la pantalla «%s».", rec.model_id.name))
            both = rec.hide_element_ids & rec.allow_element_ids
            if both:
                raise ValidationError(_("«%s» está en Ocultar y en Permitir.", both[0].name))

    def _after_change(self, roles):
        self.env.registry.clear_cache()
        roles.exists()._sync_read_access()

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for model in set(records.mapped("model")):
            self.env["soles.access.element"]._scan(model)
        records._log_change({})
        self._after_change(records.role_id)
        return records

    def write(self, vals):
        before, roles = {rec.id: rec.summary for rec in self}, self.role_id
        res = super().write(vals)
        self._log_change(before)
        self._after_change(roles | self.role_id)
        return res

    def unlink(self):
        roles = self.role_id
        for rec in self:
            self.env["soles.access.log"]._add("config", _(
                "Se quitó la configuración de «%(s)s» del rol «%(r)s».",
                s=rec.model_id.name, r=rec.role_id.name))
        res = super().unlink()
        self._after_change(roles)
        return res

    def _log_change(self, before):
        for rec in self:
            if before.get(rec.id) != rec.summary:
                self.env["soles.access.log"]._add("config", _(
                    "Pantalla «%(s)s» del rol «%(r)s»: %(d)s", s=rec.model_id.name,
                    r=rec.role_id.name, d=rec.summary or _("sin restricciones")))

    @api.model
    def _refresh_catalog(self):
        """Relee los botones de las pantallas configuradas: módulos o cambios nuevos de Studio."""
        for model in set(self.sudo().search([]).mapped("model")):
            self.env["soles.access.element"]._scan(model)
        self.env.registry.clear_cache()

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
        """Combina los roles: basta que uno permita algo para que el usuario lo tenga."""
        roles = roles.sudo()
        main = roles.filtered(lambda r: not r.is_extra)
        if not main:
            main = roles.search([("code", "=", "basico")], limit=1)
        extra = roles.filtered("is_extra")
        general = {
            cap: any(role[f"can_{cap}"] for role in main | extra) for cap, _l in CAPABILITIES}
        given = {cap for cap, _l in CAPABILITIES if any(role[f"can_{cap}"] for role in extra)}
        Element = self.env["soles.access.element"].sudo()
        screens, lines = {}, {}
        for model in set((main | extra).screen_ids.mapped("model")):
            of_model = lambda s, model=model: s.model == model  # noqa: E731
            configs = [role.screen_ids.filtered(of_model) for role in main]
            allow = {e._key() for config in configs for e in config.allow_element_ids}
            allow |= {e._key() for e in extra.screen_ids.filtered(of_model).allow_element_ids}
            # Un rol sin configurar la pantalla no la limita, y los permisos suman.
            limited = bool(configs) and all(configs)
            readonly = limited and all(c.mode == "readonly" for c in configs)
            hides = [{e._key() for e in c.hide_element_ids} for c in configs if c.mode != "readonly"]
            hide = functools.reduce(lambda a, b: a & b, hides) if limited and hides else set()
            denied = {
                cap for cap, _l in CAPABILITIES if cap not in given
                and all(not role[f"can_{cap}"] or config[f"deny_{cap}"]
                        for role, config in zip(main, configs))}
            if readonly:
                denied |= {"import", "archive", "duplicate"}
            hide -= allow
            methods = {key[2] for key in hide if key[:2] == ("button", "object")}
            if readonly:
                methods |= WRITE_METHODS | {
                    e.technical for e in Element.search([
                        ("model", "=", model), ("kind", "=", "button"),
                        ("button_type", "=", "object"), ("is_nav", "=", False)])
                    if e._key() not in allow}
                for comodel in self._visible_relations(model)[1]:
                    lines.setdefault(comodel, model)
            screens[model] = {
                "readonly": readonly, "denied": frozenset(denied), "hide": frozenset(hide),
                "allow": frozenset(allow), "methods": frozenset(methods)}
        # Las líneas del documento (productos de la entrega) siguen a su pantalla.
        for comodel in set(lines) - set(screens):
            screens[comodel] = {
                "readonly": True, "denied": frozenset({"import", "archive", "duplicate"}),
                "hide": frozenset(), "allow": frozenset(), "methods": WRITE_METHODS}
        return {"general": general, "screens": screens}

    @api.model
    def _visible_relations(self, model_name, groups=None):
        """Listas que muestra el formulario.

        Devuelve ({modelo: se ve en pantalla}, {modelos de sus líneas}).
        """
        relations, lines = {}, set()
        View = self.env["ir.ui.view"].sudo()
        tools_ = self.env["soles.access.tools"]
        off = ("1", "True", "true")

        def walk(node, current, visible, top):
            for child in node.iterchildren(tag=etree.Element):
                if groups is not None and not tools_._groups_expression_ok(child.get("groups"), groups):
                    continue
                shown = visible and child.get("invisible") not in off \
                    and child.get("column_invisible") not in off
                field = child.tag == "field" and current in self.env \
                    and self.env[current]._fields.get(child.get("name"))
                if not field:
                    walk(child, current, shown, top)
                    continue
                if groups is not None and not tools_._groups_expression_ok(field.groups, groups):
                    continue
                if field.type in ("one2many", "many2many"):
                    comodel = field.comodel_name
                    if comodel != model_name and not comodel.startswith("mail."):
                        relations[comodel] = relations.get(comodel, False) or shown
                        if top and shown and field.type == "one2many":
                            lines.add(comodel)
                if field.relational and len(child):
                    walk(child, field.comodel_name, shown, False)

        for view_type in ("form", "list"):
            view_id = View.default_view(model_name, view_type)
            if view_id:
                walk(etree.fromstring(View.browse(view_id).get_combined_arch()), model_name, True,
                     view_type == "form")
        return relations, lines

    @api.model
    def _can(self, capability, model_name=None, profile=None):
        profile = profile or self._profile()
        if profile is None:
            return True
        screen = profile["screens"].get(model_name)
        return profile["general"][capability] and not (screen and capability in screen["denied"])

    @api.model
    def _restricted(self, profile, model_name, key, is_nav=False):
        """¿El rol le quita este botón, acción o reporte?"""
        screen = profile["screens"].get(model_name)
        if not screen or key in screen["allow"]:
            return False
        if key in screen["hide"]:
            return True
        return screen["readonly"] and key[0] != "report" and not is_nav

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
        if capability:
            self._require(capability, model_name)
        screen = profile["screens"].get(model_name)
        if screen and method in screen["methods"]:
            if method in WRITE_METHODS:
                self._deny(_("Modificar (solo consulta)"), model_name)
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
        for model_name, screen in profile["screens"].items():
            for kind, button_type, name in screen["hide"]:
                if name == technical and (kind != "button" or button_type == "action"):
                    self._deny(action.name, model_name)
        bound = action.binding_model_id.model
        if bound and action.binding_type == "action":
            if self._restricted(profile, bound, ("action", False, technical)):
                self._deny(action.name, bound)
            if ("action", False, technical) not in profile["screens"].get(bound, {}).get("allow", ()):
                self._require("actions", bound)

    @api.model
    def _user_allows(self, model_name, method):
        """¿Alguno de sus roles permite este botón a propósito?"""
        profile = self._profile()
        return bool(profile) and ("button", "object", method) in \
            profile["screens"].get(model_name, {}).get("allow", ())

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
