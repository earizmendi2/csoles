"""Qué puede hacer cada usuario. Manda lo más específico:

módulo < permiso rápido < pantalla < botón, y la excepción del usuario sobre todo.
"""
from lxml import etree

from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError
from odoo.osv import expression

QUICK = [
    ("export", "Exportar"),
    ("import", "Importar"),
    ("print", "Imprimir"),
    ("cog", "Ver el engrane"),
    ("actions", "Usar las acciones del engrane"),
    ("archive", "Archivar"),
    ("duplicate", "Duplicar"),
]
SCOPES = [("all", "Todos"), ("team", "Los de su equipo"), ("own", "Solo los suyos")]
# Nombres propios de Odoo: lo que el navegador llama para cada operación. Los procesos
# internos no pasan por esta revisión: al confirmar una venta se crea su entrega aunque
# el vendedor no pueda editarla.
RPC_OPERATION = {
    "read": ("read", "search_read", "web_read", "web_search_read", "read_group", "web_read_group",
             "read_progress_bar", "search_panel_select_range", "search_panel_select_multi_range"),
    "create": ("create", "name_create", "load", "copy"),
    "write": ("write", "web_save_multi", "action_archive", "action_unarchive", "toggle_active",
              "web_resequence", "update_field_translations", "web_override_translations"),
    "unlink": ("unlink",),
}
RPC_QUICK = {
    "action_archive": "archive", "action_unarchive": "archive", "toggle_active": "archive",
    "copy": "duplicate",
}
EDIT = ("create", "write", "unlink")
OPERATION_TEXT = {
    "read": "Ver", "create": "Crear", "write": "Modificar", "unlink": "Borrar"}


class SolesAccessProfile(models.AbstractModel):
    _name = "soles.access.profile"
    _description = "Permisos efectivos de un usuario"

    # ------------------------------------------------------------------ configuración
    @api.model
    def _screen_config(self, config, model_name):
        return config["screens"].setdefault(
            model_name, {"ops": {}, "quick": {}, "elements": {}, "scope": None})

    @api.model
    def _config(self, role, exceptions=None):
        """Suma el rol base, el rol y las excepciones, en ese orden."""
        config = {"quick": {}, "modules": {}, "screens": {}}
        for step in role.sudo()._chain():
            for cap, _label in QUICK:
                if step[f"quick_{cap}"]:
                    config["quick"][cap] = step[f"quick_{cap}"] == "allow"
            for line in step.module_ids:
                config["modules"][line.menu_id.id] = line.mode == "allow"
            for screen in step.screen_ids:
                target = self._screen_config(config, screen.model)
                for op in RPC_OPERATION:
                    if screen[f"perm_{op}"]:
                        target["ops"][op] = screen[f"perm_{op}"] == "allow"
                for cap, _label in QUICK:
                    if screen[f"quick_{cap}"]:
                        target["quick"][cap] = screen[f"quick_{cap}"] == "allow"
                for line in screen.line_ids:
                    target["elements"][line.element_id._key()] = line.mode == "allow"
                if screen.scope:
                    target["scope"] = (screen.scope, tuple(screen.owner_ids.mapped("path")))
        for exc in (exceptions or ()):
            allow = exc.mode == "allow"
            if exc.target == "module":
                config["modules"][exc.menu_id.id] = allow
            elif exc.target == "quick" and not exc.model_id:
                config["quick"][exc.quick] = allow
                for screen in config["screens"].values():
                    screen["quick"].pop(exc.quick, None)
            else:
                target = self._screen_config(config, exc.model)
                if exc.target == "quick":
                    target["quick"][exc.quick] = allow
                elif exc.target == "operation":
                    target["ops"][exc.operation] = allow
                elif exc.target == "element":
                    target["elements"][exc.element_id._key()] = allow
                elif exc.target == "scope":
                    paths = tuple(exc.owner_ids.mapped("path"))
                    if not paths and target["scope"]:
                        paths = target["scope"][1]
                    target["scope"] = (exc.scope, paths)
        return config

    @api.model
    def _is_readonly(self, ops):
        return all(ops.get(op) is False for op in EDIT)

    # ------------------------------------------------------------------ perfil
    @api.model
    def _get(self, user=None):
        """Lo que aplica al usuario, o None si no tiene rol."""
        uid = user.id if user else self.env.uid
        if not uid or uid == api.SUPERUSER_ID:
            return None
        return self._cached(uid, fields.Date.today())

    @api.model
    @tools.ormcache("uid", "day")
    def _cached(self, uid, day):
        user = self.env["res.users"].sudo().browse(uid)
        if not user.soles_role_id:
            return None
        role = user.soles_role_id
        config = self._config(role, user._soles_exceptions())
        # Para guardar un registro nuevo, Odoo también lo edita por dentro: ese acceso se da junto
        # con «Crear», así que hay que cerrar la edición desde fuera si nadie la permitió.
        only_create = [model for model, data in config["screens"].items()
                       if data["ops"].get("create") and data["ops"].get("write") is None]
        if only_create:
            access = self.env["soles.access.tools"]._access_map(
                self._base_groups(config, role._chain()))
            for model in only_create:
                if "write" not in access.get(model, ()):
                    config["screens"][model]["ops"]["write"] = False
        return self._build(config)

    @api.model
    def _build(self, config):
        Element = self.env["soles.access.element"].sudo()
        screens, scopes, readonly_lines = {}, {}, set()
        for model, data in config["screens"].items():
            if model not in self.env:
                continue
            ops = data["ops"]
            readonly = self._is_readonly(ops)
            allow = {key for key, ok in data["elements"].items() if ok}
            hide = {key for key, ok in data["elements"].items() if not ok}
            denied = {op for op in RPC_OPERATION if ops.get(op) is False}
            methods = {name: op for op in denied for name in RPC_OPERATION[op]}
            if {"create", "write"} <= denied:
                methods["web_save"] = "write"
            quick = dict(data["quick"])
            if "create" in denied:
                quick.update({"import": False, "duplicate": False})
            if "write" in denied:
                quick["archive"] = False
            buttons = {key[2] for key in hide if key[:2] == ("button", "object")}
            if readonly:
                buttons |= {
                    e.technical for e in Element.search([
                        ("model", "=", model), ("kind", "=", "button"),
                        ("button_type", "=", "object"), ("is_nav", "=", False)])
                    if e._key() not in allow}
            relations = {}
            if readonly or data["scope"]:
                relations = self._line_fields(model)
            if readonly:
                readonly_lines |= set(relations)
            if data["scope"]:
                scopes.setdefault(model, []).append((*data["scope"], None))
                for comodel, inverse in relations.items():
                    if inverse:
                        scopes.setdefault(comodel, []).append((*data["scope"], inverse))
            screens[model] = {
                "readonly": readonly, "denied": frozenset(denied), "quick": quick,
                "hide": frozenset(hide), "allow": frozenset(allow), "methods": methods,
                "buttons": frozenset(buttons)}
        # Las líneas del documento (productos de la entrega) siguen a su pantalla.
        for comodel in readonly_lines - set(screens):
            screens[comodel] = {
                "readonly": True, "denied": frozenset(EDIT),
                "quick": {"import": False, "archive": False, "duplicate": False},
                "hide": frozenset(), "allow": frozenset(), "buttons": frozenset(),
                "methods": {"web_save": "write", **{
                    name: op for op in EDIT for name in RPC_OPERATION[op]}}}
        return {
            "general": {cap: config["quick"].get(cap, False) for cap, _label in QUICK},
            "screens": screens, "scopes": scopes,
            "closed_menus": frozenset(m for m, ok in config["modules"].items() if not ok),
        }

    @api.model
    def _line_fields(self, model_name):
        """{modelo de las líneas visibles: campo que regresa al documento}."""
        lines = self._visible_relations(model_name)[1]
        result = dict.fromkeys(lines)
        for field in self.env[model_name]._fields.values():
            if field.type == "one2many" and field.comodel_name in lines and field.inverse_name:
                inverse = self.env[field.comodel_name]._fields.get(field.inverse_name)
                if inverse and inverse.store and inverse.type == "many2one" \
                        and inverse.comodel_name == model_name:
                    result[field.comodel_name] = inverse.name
        return result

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

    # ------------------------------------------------------------------ preguntas
    @api.model
    def _can(self, cap, model_name=None, profile=None):
        profile = profile or self._get()
        if profile is None:
            return True
        screen = profile["screens"].get(model_name)
        return (screen["quick"] if screen else {}).get(cap, profile["general"][cap])

    @api.model
    def _restricted(self, profile, model_name, key, is_nav=False):
        """¿Se le quita este botón, acción o reporte?"""
        screen = profile["screens"].get(model_name)
        if not screen or key in screen["allow"]:
            return False
        return key in screen["hide"] or screen["readonly"] and key[0] != "report" and not is_nav

    @api.model
    def _allows(self, model_name, key):
        profile = self._get()
        return bool(profile) and key in profile["screens"].get(model_name, {}).get("allow", ())

    @api.model
    def _scope_domain(self, model_name):
        """Registros que ve según «Qué registros ve», o None si nadie lo eligió."""
        profile = None if self.env.su else self._get()
        scopes = (profile or {}).get("scopes", {}).get(model_name)
        if not scopes:
            return None
        domains = []
        for scope, paths, inverse in scopes:
            if scope == "all":
                continue
            users = [self.env.uid] if scope == "own" else self._team_users(self.env.uid)
            prefix = f"{inverse}." if inverse else ""
            domain = expression.OR([[(prefix + path, "in", users)] for path in paths]) \
                if paths else expression.FALSE_DOMAIN
            if inverse:
                domain = expression.OR([[(inverse, "=", False)], domain])
            domains.append(domain)
        return expression.AND(domains) if domains else []

    @api.model
    @tools.ormcache("uid")
    def _team_users(self, uid):
        """Quienes comparten equipo de ventas con el usuario, y él mismo."""
        teams = self.env["crm.team"].sudo().search(
            ["|", ("user_id", "=", uid), ("member_ids", "in", [uid])])
        return sorted({uid, *teams.member_ids.ids, *teams.user_id.ids})

    # ------------------------------------------------------------------ bloqueo
    @api.model
    def _deny(self, what, model_name=None):
        if model_name:
            what = _("%(w)s en %(m)s", w=what,
                     m=self.env["soles.access.tools"]._model_label(model_name))
        self.env["soles.access.log"]._add_blocked(what)
        raise AccessError(_(
            "Tu rol no permite: %s.\n\nSi lo necesitas para tu trabajo, solicítalo a TI.", what))

    @api.model
    def _require(self, cap, model_name=None):
        if not self._can(cap, model_name):
            self._deny(dict(QUICK)[cap], model_name)

    @api.model
    def _require_operation(self, operation, model_name):
        profile = self._get()
        if profile and operation in profile["screens"].get(model_name, {}).get("denied", ()):
            self._deny(OPERATION_TEXT[operation], model_name)

    @api.model
    def _check_rpc(self, model_name, method):
        """Se llama por cada petición externa: navegador, XML-RPC y JSON-RPC."""
        profile = self._get()
        if profile is None:
            return
        screen = profile["screens"].get(model_name)
        if screen and method in screen["methods"]:
            self._deny(OPERATION_TEXT[screen["methods"][method]], model_name)
        if method in RPC_QUICK:
            self._require(RPC_QUICK[method], model_name)
        if screen and method in screen["buttons"]:
            element = self.env["soles.access.element"].sudo().search([
                ("model", "=", model_name), ("kind", "=", "button"),
                ("button_type", "=", "object"), ("technical", "=", method)], limit=1)
            self._deny(element.name or method, model_name)

    @api.model
    def _check_action(self, action):
        """Acciones y reportes: botones de tipo acción, engrane e imprimir."""
        profile = self._get()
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
            key = ("action", False, technical)
            if self._restricted(profile, bound, key):
                self._deny(action.name, bound)
            if not self._allows(bound, key):
                self._require("actions", bound)

    # ------------------------------------------------------------------ permisos de datos
    @api.model
    def _base_groups(self, config, roles):
        """Grupos de Odoo que resultan del rol y de sus módulos."""
        groups = self.env.ref("base.group_user").sudo() | roles.group_ids
        Module, Menu = self.env["soles.access.module"], self.env["ir.ui.menu"]
        for menu_id, ok in config["modules"].items():
            if ok:
                groups |= Module._full_groups(Menu.browse(menu_id))
        if config["quick"].get("export") or any(
                s["quick"].get("export") for s in config["screens"].values()):
            groups |= self.env.ref("base.group_allow_export").sudo()
        return self.env["soles.access.tools"]._closure(groups)

    @api.model
    def _wanted_access(self, config, own):
        """Lo que las pantallas piden y los grupos de Odoo no dan.

        Se calcula con la vista real: lo que se ve en pantalla se puede leer; lo que la vista
        pide pero no muestra se abre vacío, para que no salga error ni se expongan datos.
        """
        wanted = {}

        def add(name, perms, shown):
            if name in self.env and not self.env[name]._transient and not self.env[name]._abstract:
                old = wanted.setdefault(name, [set(), False])
                old[0] |= perms
                old[1] |= shown

        for model, data in config["screens"].items():
            ops = data["ops"]
            allowed = {op for op, ok in ops.items() if ok}
            if model not in self.env or ops.get("read") is False or not (
                    allowed or self._is_readonly(ops)):
                continue
            add(model, allowed | {"read"} | ({"write"} if "create" in allowed else set()), True)
            for comodel, shown in self._visible_relations(model, own)[0].items():
                add(comodel, {"read"}, shown)
            if allowed & {"create", "write"}:
                for comodel in self._line_fields(model):
                    add(comodel, {"read", *EDIT}, True)
        access = self.env["soles.access.tools"]._access_map(own)
        result = {}
        for name, (perms, shown) in wanted.items():
            missing = perms - access.get(name, set())
            if missing:
                result[name] = (missing, shown or "read" not in missing)
        return result

    @api.model
    def _sync_group(self, group, name, wanted):
        """Deja el grupo propio con exactamente esos accesos. Devuelve el grupo o vacío."""
        Access = self.env["ir.model.access"].sudo().with_context(active_test=False)
        Rule = self.env["ir.rule"].sudo().with_context(active_test=False)
        group = group.sudo()
        if not wanted:
            self._drop_technical(group)
            return group.browse()
        if not group:
            group = group.create({
                "name": name, "comment": _("Lo administra Accesos Soles. No editar a mano."),
                "category_id": self.env.ref("soles_access.module_category_access").id})
        elif group.name != name:
            group.name = name
        current = {a.model_id.model: a for a in Access.search([("group_id", "=", group.id)])}
        rules = {r.model_id.model: r for r in Rule.search([("groups", "in", group.ids)])}
        for model in set(current) - set(wanted):
            current[model].unlink()
        for model in set(rules) - {m for m, (_p, shown) in wanted.items() if not shown}:
            rules[model].unlink()
        for model, (perms, shown) in wanted.items():
            values = {f"perm_{op}": op in perms for op in RPC_OPERATION}
            model_id = self.env["ir.model"]._get_id(model)
            if model not in current:
                Access.create({"name": f"soles_access {name}: {model}", "model_id": model_id,
                               "group_id": group.id, **values})
            elif any(current[model][key] != value for key, value in values.items()):
                current[model].write(values)
            if not shown and model not in rules:
                Rule.create({
                    "name": f"soles_access {name}: {model} sin datos", "model_id": model_id,
                    "groups": [(6, 0, group.ids)],
                    "domain_force":
                        f"[(1, '=', 1)] if user._soles_reads_elsewhere('{model}') else [(0, '=', 1)]"})
        return group

    @api.model
    def _drop_technical(self, groups):
        groups = groups.sudo()
        self.env["ir.model.access"].sudo().with_context(active_test=False).search(
            [("group_id", "in", groups.ids)]).unlink()
        self.env["ir.rule"].sudo().with_context(active_test=False).search(
            [("groups", "in", groups.ids)]).unlink()
        groups.unlink()

    @api.model
    def _changed(self, roles=None, users=None):
        """Aplica un cambio de configuración a los roles que lo heredan y a sus usuarios."""
        if self.env.context.get("soles_defer"):  # la pantalla de roles aplica todo junto al final
            return
        self.env.registry.clear_cache()
        roles = (roles or self.env["soles.access.role"]).sudo().exists()._descendants()
        for role in roles:
            config = self._config(role)
            own = self._base_groups(config, role._chain())
            group = self._sync_group(
                role.group_id, _("Rol: %s", role.name), self._wanted_access(config, own))
            if role.group_id != group:
                role.group_id = group
        users = (users or self.env["res.users"]).sudo().exists() | roles.with_context(
            active_test=False).assigned_user_ids
        users._soles_sync()
