"""Lo que piden las pantallas de Accesos Soles (static/src/app). Todo exige administrador."""
from lxml import etree

from odoo import _, api, models
from odoo.exceptions import UserError
from odoo.osv import expression

from .access_tools import OPERATIONS
from .profile import QUICK

OPS = [op for op, _label in OPERATIONS]
CAPS = [cap for cap, _label in QUICK]
FULL = {"ir.ui.menu.full_list": True}


class SolesAccessApp(models.AbstractModel):
    _name = "soles.access.app"
    _description = "Pantallas de Accesos Soles"

    def _manager(self):
        self.env["res.users"]._soles_require_manager()

    # ------------------------------------------------------------------ roles
    @api.model
    def roles(self):
        self._manager()
        return [{"id": r.id, "name": r.name, "code": r.code or "", "parent_id": r.parent_id.id,
                 "parent": r.parent_id.name or "", "users": r.user_count}
                for r in self.env["soles.access.role"].search([])]

    @api.model
    def role(self, role_id):
        """El rol con sus cambios (own) y lo que resulta sin ellos (base)."""
        self._manager()
        Profile = self.env["soles.access.profile"]
        role = self.env["soles.access.role"].browse(role_id).exists()
        if not role:
            raise UserError(_("Ese rol ya no existe."))
        parent = Profile._config(role.parent_id)
        return {
            "id": role.id, "name": role.name, "code": role.code or "",
            "description": role.description or "", "parent_id": role.parent_id.id,
            "users": role.user_count, "jobs": [[j.id, j.name] for j in role.sudo().job_ids],
            "groups": [[g.id, g.full_name] for g in role.sudo().group_ids],
            "inherited_groups": role.inherited_group_ids.sudo().mapped("full_name"),
            "parents": [[r.id, r.name] for r in self.env["soles.access.role"].search(
                [("id", "not in", role._descendants().ids)])],
            "quick": {cap: role[f"quick_{cap}"] or "" for cap in CAPS},
            "base_quick": {cap: parent["quick"].get(cap, False) for cap in CAPS},
            "modules": {line.menu_id.id: line.mode for line in role.module_ids},
            "menus": self._menus(role, parent),
            "screens": [self._screen_data(role, s.model_id, parent, s) for s in role.screen_ids],
        }

    @api.model
    def _menus(self, role, parent):
        """Módulos con sus submenús, y si el rol los abre sin contar sus propios cambios."""
        Profile = self.env["soles.access.profile"]
        menus = self.env["ir.ui.menu"].sudo().with_context(**FULL).search([])
        groups = Profile._base_groups(parent, role.parent_id._chain()) | self.env[
            "soles.access.tools"]._closure(role.sudo().group_ids)
        access = self.env["soles.access.tools"]._access_map(groups)
        # Lo reservado al modo desarrollador no se ve en el uso normal.
        groups -= self.env.ref("base.group_no_one")
        children = {}
        for menu in menus:
            children.setdefault(menu.parent_id.id, []).append(menu)
        models_ = {}
        for action in {m.action for m in menus if m.action}:
            models_[action] = action.res_model if action._name == "ir.actions.act_window" else (
                action.model_name if action._name in ("ir.actions.server", "ir.actions.report")
                and "model_name" in action._fields else False)

        def opens(menu):
            if menu.groups_id and not menu.groups_id & groups:
                return False
            if menu.action:
                model = models_[menu.action]
                if not model or "read" in access.get(model, ()):
                    return True
            return any(opens(child) for child in children.get(menu.id, ()))

        def flat(menu, depth):
            result = []
            for child in children.get(menu.id, ()):
                model = models_.get(child.action) or ""
                inner = flat(child, depth + 1)
                if not inner and not child.action:
                    continue
                known = model in self.env and not self.env[model]._transient
                result.append({
                    "id": child.id, "name": child.name, "depth": depth, "model": model if known else "",
                    "closed": parent["modules"].get(child.id) is False})
                result += inner
            return result

        def complete(root):
            """Odoo ya lo da entero a cualquiera (Conversaciones, por ejemplo)."""
            return opens(root) and self.env["soles.access.module"]._full_groups(root) <= groups

        return [{
            "id": root.id, "name": root.name,
            "icon": f"/web/image/ir.ui.menu/{root.id}/web_icon_data" if root.web_icon_data else "",
            "base": parent["modules"].get(root.id, opens(root)),
            "base_full": bool(parent["modules"].get(root.id, complete(root))),
            "locked": self.env["soles.access.module"]._only_system(root),
            "gives": self.env["soles.access.module"]._full_groups(root).mapped("full_name"),
            "children": flat(root, 0),
        } for root in children.get(False, ())]

    @api.model
    def _screen_data(self, role, model, parent=None, screen=None):
        """Una pantalla: cambios del rol y punto de partida, con todos sus botones."""
        Profile = self.env["soles.access.profile"]
        name = model.sudo().model
        if name not in self.env:
            return False
        parent = parent or Profile._config(role.parent_id)
        base = parent["screens"].get(name, {"ops": {}, "quick": {}, "elements": {}, "scope": None})
        catalog = self.env["soles.access.element"]._scan(name)
        owners = self.env["soles.access.owner"]._scan(name)
        lines = {line.element_id.id: line.mode for line in screen.line_ids} if screen else {}
        catalog |= self.env["soles.access.element"].browse(list(lines))
        groups = Profile._base_groups(Profile._config(role), role._chain())
        access = self.env["soles.access.tools"]._access_map(groups).get(name, set())
        paths = {o.path: o.id for o in owners}
        reserved = self._reserved_buttons(name, groups)
        return {
            "model_id": model.id, "model": name, "name": model.sudo().name,
            "ops": {op: (screen and screen[f"perm_{op}"]) or "" for op in OPS},
            "base_ops": {op: base["ops"].get(op, op in access) for op in OPS},
            "quick": {cap: (screen and screen[f"quick_{cap}"]) or "" for cap in CAPS},
            "explicit_ops": base["ops"], "base_quick": base["quick"],
            "scope": (screen and screen.scope) or "", "base_scope": base["scope"][0] if base["scope"] else "",
            "owners": screen.owner_ids.ids if screen else [],
            "base_owners": [paths[p] for p in base["scope"][1] if p in paths] if base["scope"] else [],
            "owner_options": [[o.id, o.name] for o in owners],
            "lines": lines, "elements": [dict(
                self._element_data(e, base["elements"].get(e._key())), reserved=e._key() in reserved)
                for e in catalog.sorted(lambda e: (e.kind != "button", e.is_nav, e.kind, e.name))],
        }

    @api.model
    def _reserved_buttons(self, model_name, groups):
        """Botones que Odoo solo muestra a grupos que este rol no tiene."""
        shown, reserved, tools_ = set(), set(), self.env["soles.access.tools"]
        Element = self.env["soles.access.element"]
        for view in self.env["ir.ui.view"].sudo().search([
                ("model", "=", model_name), ("type", "in", ("form", "list")), ("mode", "=", "primary")]):
            try:
                arch = etree.fromstring(view.get_combined_arch())
            except Exception:  # una vista rota no impide configurar las demás
                continue
            for node, node_model in Element._walk_buttons(arch, model_name):
                if node_model == model_name:
                    ok = all(tools_._groups_expression_ok(n.get("groups"), groups)
                             for n in [node, *node.iterancestors()])
                    (shown if ok else reserved).add(("button", node.get("type"), node.get("name")))
        return reserved - shown

    @api.model
    def _element_data(self, element, base=None):
        technical = element.technical
        if element.kind != "button" or element.button_type == "action":
            action = technical.isdigit() and self.env["ir.actions.actions"].sudo().browse(
                int(technical)).exists()
            action = action and self.env[action.type].sudo().browse(action.id)
            technical = action and action.get_external_id().get(action.id) or f"acción {technical}"
        return {"id": element.id, "name": element.name, "technical": technical, "kind": element.kind,
                "type": element.button_type or "", "nav": element.is_nav,
                "base": "" if base is None else "allow" if base else "deny"}

    @api.model
    def screen(self, role_id, model_name):
        self._manager()
        role = self.env["soles.access.role"].browse(role_id)
        model = self.env["ir.model"]._get(model_name)
        if not model or model_name not in self.env:
            raise UserError(_("No existe el objeto «%s».", model_name))
        screen = role.screen_ids.filtered(lambda s: s.model_id == model)
        return self._screen_data(role, model, None, screen)

    @api.model
    def refresh_screens(self, role_id, modules, model_names):
        """Al dar o quitar un módulo cambia lo que Odoo abre en las pantallas ya abiertas."""
        self._manager()
        Profile, tools_ = self.env["soles.access.profile"], self.env["soles.access.tools"]
        role = self.env["soles.access.role"].browse(role_id)
        config, parent = Profile._config(role), Profile._config(role.parent_id)
        config["modules"] = parent["modules"] | {
            int(menu): mode == "allow" for menu, mode in modules.items() if mode}
        groups = Profile._base_groups(config, role._chain())
        access, result = tools_._access_map(groups), {}
        for name in model_names:
            ops = parent["screens"].get(name, {}).get("ops", {})
            reserved = self._reserved_buttons(name, groups)
            elements = self.env["soles.access.element"].search([("model", "=", name)])
            result[name] = {
                "base_ops": {op: ops.get(op, op in access.get(name, ())) for op in OPS},
                "reserved": [e.id for e in elements if e._key() in reserved]}
        return result

    @api.model
    def find_screens(self, text):
        """Pantallas por nombre u objeto técnico."""
        self._manager()
        names = ["|", ("name", "ilike", text), ("model", "ilike", text)] if text else []
        records = self.env["ir.model"].sudo().search(names, limit=60, order="transient, name")
        records = records.filtered(lambda m: m.model in self.env and not self.env[m.model]._abstract)
        exact = (text or "").strip().lower()
        return [[m.model, m.name] for m in records.sorted(
            lambda m: (exact not in (m.model, m.name.lower()), m.transient, len(m.name)))[:15]]

    @api.model
    def add_method(self, model_name, method):
        """Bloqueo por objeto y método. Devuelve el elemento para marcarlo en la pantalla."""
        self._manager()
        return self._element_data(self.env["soles.access.element"]._from_method(model_name, method))

    @api.model
    def save_role(self, role_id, data):
        """Aplica juntos los cambios de la pantalla y al final actualiza a los usuarios."""
        self._manager()
        role = self.env["soles.access.role"].browse(role_id).with_context(soles_defer=True)
        values = {key: data[key] for key in ("name", "description", "parent_id") if key in data}
        values.update({f"quick_{cap}": data["quick"].get(cap) or False for cap in CAPS})
        values["job_ids"] = [(6, 0, data["jobs"])]
        values["group_ids"] = [(6, 0, data["groups"])]
        changed = {}
        for key, value in values.items():
            now = role.sudo()[key]
            if isinstance(value, list):
                if set(now.ids) != set(value[0][2]):
                    changed[key] = value
            elif (now.id if key == "parent_id" else now or False) != (value or False):
                changed[key] = value
        if changed:
            role.write(changed)
        # Módulos y submenús
        wanted = {int(menu): mode for menu, mode in data["modules"].items() if mode}
        for line in role.module_ids:
            mode = wanted.pop(line.menu_id.id, None)
            if not mode:
                line.unlink()
            elif mode != line.mode:
                line.mode = mode
        role.module_ids.create(
            [{"role_id": role.id, "menu_id": menu, "mode": mode} for menu, mode in wanted.items()])
        # Pantallas
        current = {s.model_id.id: s for s in role.screen_ids}
        for item in data["screens"]:
            screen = current.pop(item["model_id"], role.screen_ids.browse())
            lines = {int(e): mode for e, mode in item["lines"].items() if mode}
            vals = {f"perm_{op}": item["ops"].get(op) or False for op in OPS}
            vals.update({f"quick_{cap}": item["quick"].get(cap) or False for cap in CAPS})
            vals["scope"] = item["scope"] or False
            owners = item["owners"] if item["scope"] in ("team", "own") else []
            if not any(vals.values()) and not lines:
                screen.unlink()
                continue
            if screen and all((screen[k] or False) == v for k, v in vals.items()) \
                    and set(screen.owner_ids.ids) == set(owners) \
                    and {line.element_id.id: line.mode for line in screen.line_ids} == lines:
                continue
            commands = []
            for line in screen.line_ids:
                mode = lines.pop(line.element_id.id, None)
                if not mode:
                    commands.append((2, line.id))
                elif mode != line.mode:
                    commands.append((1, line.id, {"mode": mode}))
            commands += [(0, 0, {"element_id": e, "mode": mode}) for e, mode in lines.items()]
            vals.update(owner_ids=[(6, 0, owners)], line_ids=commands)
            if screen:
                screen.write(vals)
            else:
                screen.create(dict(vals, role_id=role.id, model_id=item["model_id"]))
        for screen in current.values():
            screen.unlink()
        role = role.with_context(soles_defer=False)
        role._require_can_manage()
        self.env["soles.access.profile"]._changed(roles=role)
        return True

    @api.model
    def create_role(self, name, parent_id=False, copy_id=False):
        self._manager()
        Role = self.env["soles.access.role"]
        if not (name or "").strip():
            raise UserError(_("Escribe el nombre del rol."))
        if copy_id:
            return Role.browse(copy_id).copy({"name": name.strip()}).id
        return Role.create({"name": name.strip(), "parent_id": parent_id or Role._basic_role().id}).id

    @api.model
    def delete_role(self, role_id):
        self._manager()
        self.env["soles.access.role"].browse(role_id).unlink()
        return True

    @api.model
    def search_names(self, model_name, text, selected):
        """Listas de puestos y de grupos de Odoo para la ficha del rol."""
        self._manager()
        if model_name not in ("hr.job", "res.groups"):
            raise UserError(_("Lista no disponible."))
        domain = [("id", "not in", selected)]
        if model_name == "res.groups":
            domain += [("soles_archived", "=", False), ("soles_technical", "=", False),
                       ("share", "=", False), ("full_name", "ilike", text or "")]
        else:
            domain += [("name", "ilike", text or "")]
        return [[r.id, r.full_name if model_name == "res.groups" else r.name]
                for r in self.env[model_name].sudo().search(domain, limit=12)]

    # ------------------------------------------------------------------ usuarios
    @api.model
    def users(self):
        self._manager()
        users = self.env["res.users"].search(
            [("share", "=", False), ("id", "!=", api.SUPERUSER_ID)], order="name")
        return [{"id": u.id, "name": u.name, "login": u.login, "job": u.soles_job or "",
                 "role_id": u.soles_role_id.id, "role": u.soles_role_id.name or "",
                 "suggested_id": u.soles_suggested_role_id.id, "suggested": u.soles_suggested_role_id.name or "",
                 "exceptions": u.soles_exception_count} for u in users]

    @api.model
    def assign(self, user_ids, role_id):
        """Un rol a varios. Sin rol: a cada quien el de su puesto."""
        self._manager()
        users, plan = self.env["res.users"].browse(user_ids), {}
        for user in users:
            role = self.env["soles.access.role"].browse(role_id) if role_id else user.soles_suggested_role_id
            if role:
                plan[role] = plan.get(role, users.browse()) | user
        system = self.env.ref("base.group_system")
        for role, people in plan.items():
            if self.env.user in people and system not in role.sudo().effective_group_ids:
                raise UserError(_(
                    "Te quitarías tu propio acceso de administrador. Quítate de la selección."))
            people._soles_apply(role)
        return sum(len(people) for people in plan.values())

    @api.model
    def release(self, user_ids):
        self._manager()
        return self.env["res.users"].browse(user_ids).action_soles_release()

    # ------------------------------------------------------------------ excepciones
    @api.model
    def exceptions(self, ended=False):
        self._manager()
        records = self.env["soles.access.exception"].with_context(active_test=False).search(
            [("is_current", "=", not ended)], limit=300)
        return [{"id": e.id, "user": e.user_id.name, "role": e.sudo().role_id.name or "", "what": e.what,
                 "technical": f"{e.model}.{e.element_id.technical}"
                 if e.target == "element" and e.element_id.button_type == "object" else e.model or "",
                 "change": e.change, "allow": e.mode == "allow", "scope": e.target == "scope",
                 "reason": e.reason, "date_to": e.date_to and e.date_to.strftime("%d/%m/%Y") or ""}
                for e in records]

    @api.model
    def screen_options(self, model_name):
        """Botones y datos de una pantalla, para la excepción."""
        self._manager()
        elements = self.env["soles.access.element"]._scan(model_name)
        return {"model_id": self.env["ir.model"]._get_id(model_name),
                "elements": [self._element_data(e) for e in elements],
                "owners": [[o.id, o.name] for o in self.env["soles.access.owner"]._scan(model_name)]}

    @api.model
    def exception_options(self):
        self._manager()
        menus = self.env["ir.ui.menu"].sudo().with_context(**FULL).search([("parent_id", "=", False)])
        return {"modules": [[m.id, m.name] for m in menus],
                "users": [[u["id"], u["name"], u["role"]] for u in self.users() if u["role_id"]]}

    @api.model
    def add_exception(self, values):
        self._manager()
        allowed = {"user_id", "target", "model_id", "element_id", "operation", "quick", "scope",
                   "menu_id", "mode", "reason", "date_to"}
        vals = {key: value or False for key, value in values.items() if key in allowed}
        if not (vals.get("reason") or "").strip():
            raise UserError(_("Escribe el motivo para guardar."))
        vals["owner_ids"] = [(6, 0, values.get("owner_ids") or [])]
        self.env["soles.access.exception"].create(vals)
        return True

    @api.model
    def end_exception(self, exception_id):
        self._manager()
        return self.env["soles.access.exception"].browse(exception_id).action_end()

    # ------------------------------------------------------------------ grupos
    @api.model
    def groups(self, custom=True, text=""):
        self._manager()
        domain = [("soles_custom", "=", custom), ("soles_technical", "=", False),
                  ("share", "=", False), ("soles_archived", "=", False)]
        if text:
            domain = expression.AND([domain, [("full_name", "ilike", text)]])
        Groups = self.env["res.groups"]
        return {"total": Groups.search_count([("soles_technical", "=", False)]),
                "groups": [{"id": g.id, "name": g.full_name, "users": g.soles_user_count,
                            "access": g.soles_access_count, "rules": g.soles_rule_count}
                           for g in Groups.search(domain)]}

    @api.model
    def group(self, group_id):
        self._manager()
        group = self.env["res.groups"].browse(group_id)
        accesses = group.sudo().with_context(active_test=False).soles_all_access_ids
        labels = dict(OPERATIONS)
        return {
            "id": group.id, "name": group.full_name, "custom": group.soles_custom,
            "origin": group.soles_origin, "archived": group.soles_archived,
            "can_clean": group.soles_custom and self.env["soles.access.tools"]._is_system(),
            "overridden": (group.soles_overridden or "").split("\n") if group.soles_overridden else [],
            "usage": (group.soles_usage or "").split("\n") if group.soles_usage else [],
            "roles": group.soles_role_ids.mapped("name"), "rules": group.soles_rule_count,
            "access": [{"id": a.id, "name": a.model_id.name, "model": a.model_id.model, "active": a.active,
                        "can": ", ".join(labels[op] for op in OPS if a[f"perm_{op}"]) or _("Nada")}
                       for a in accesses.sorted(lambda a: (a.model_id.name or "", a.id))],
            "users": [{"id": u.id, "name": u.name, "role": u.soles_role_id.name or ""}
                      for u in group.sudo().users.filtered(lambda u: not u.share).sorted("name")],
        }

    @api.model
    def clean_group(self, group_id, access, users_out):
        """access: {acceso: vigente}; users_out: a quién se le quita. Guarda respaldo antes."""
        self._manager()
        group = self.env["res.groups"].browse(group_id).with_context(soles_group_review=True)
        group.write({
            "soles_all_access_ids": [(1, int(a), {"active": bool(on)}) for a, on in access.items()],
            "users": [(3, user_id) for user_id in users_out]})
        return True

    @api.model
    def archive_group(self, group_id):
        self._manager()
        return self.env["res.groups"].browse(group_id).action_soles_archive()
