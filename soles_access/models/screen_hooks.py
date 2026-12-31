from lxml import etree

from odoo import api, models
from odoo.osv import expression
from odoo.tools.safe_eval import safe_eval

# Atributos con los que Odoo apaga cada operación en una vista.
VIEW_ATTRIBUTES = {
    "create": ("create", "quick_create", "group_create"),
    "write": ("edit", "group_edit", "records_draggable", "multi_edit"),
    "unlink": ("delete", "group_delete"),
}


class Base(models.AbstractModel):
    _inherit = "base"

    @api.model
    def get_view(self, view_id=None, view_type="form", **options):
        result = super().get_view(view_id, view_type, **options)
        if self.env.su or not result.get("arch"):
            return result
        Profile = self.env["soles.access.profile"]
        profile = Profile._get()
        if profile is None:
            return result
        arch = etree.fromstring(result["arch"])
        # El cliente de Odoo ya entiende estos atributos.
        if not Profile._can("export", self._name, profile):
            arch.set("export_xlsx", "0")
            arch.set("soles_no_export", "1")
        if not Profile._can("import", self._name, profile):
            arch.set("import", "0")
        if not Profile._can("duplicate", self._name, profile):
            arch.set("duplicate", "0")
        if not Profile._can("archive", self._name, profile):
            arch.set("archivable", "0")
            arch.set("soles_no_archive", "1")
        if not Profile._can("cog", self._name, profile):
            arch.set("soles_no_cog", "1")
        screen = profile["screens"].get(self._name)
        readonly = bool(screen and screen["readonly"])
        if readonly:
            arch.set("soles_readonly", "1")
        for operation in (screen or {}).get("denied", ()):
            for name in VIEW_ATTRIBUTES.get(operation, ()):
                arch.set(name, "0")
        if profile["screens"]:
            for node, model_name in list(
                    self.env["soles.access.element"]._walk_buttons(arch, self._name)):
                key = ("button", node.get("type"), node.get("name"))
                is_nav = "oe_stat_button" in (node.get("class") or "").split()
                restricted = Profile._restricted(profile, model_name, key, is_nav)
                if readonly and model_name != self._name and model_name not in profile["screens"]:
                    restricted = not is_nav
                if not restricted:
                    continue
                parent = node.getparent()
                if parent is not None and parent.tag == "header" and view_type != "form":
                    parent.remove(node)
                    continue
                node.set("invisible", "True")
                if parent is not None and parent.tag in ("list", "tree"):
                    node.set("column_invisible", "True")
        return dict(result, arch=etree.tostring(arch, encoding="unicode"))

    def web_save(self, vals, specification, next_id=None):
        # El navegador usa el mismo método para crear y para editar.
        if not self.env.su:
            self.env["soles.access.profile"]._require_operation(
                "write" if self else "create", self._name)
        return super().web_save(vals, specification, next_id=next_id)

    def export_data(self, fields_to_export):
        if not self.env.su:
            self.env["soles.access.profile"]._require("export", self._name)
        return super().export_data(fields_to_export)

    @api.model
    def load(self, fields, data):
        # También lo usa el asistente de importación de Excel y CSV.
        if not self.env.su:
            self.env["soles.access.profile"]._require("import", self._name)
        return super().load(fields, data)


class IrActionsActions(models.Model):
    _inherit = "ir.actions.actions"

    @api.model
    def get_bindings(self, model_name):
        bindings = super().get_bindings(model_name)
        Profile = self.env["soles.access.profile"]
        profile = None if self.env.su else Profile._get()
        if profile is None:
            return bindings
        allow = profile["screens"].get(model_name, {}).get("allow", ())
        result = {}
        for binding, actions in bindings.items():
            kind = "report" if binding == "report" else "action"
            general = Profile._can("print" if kind == "report" else "actions", model_name)
            visible = [
                a for a in actions if (kind, False, str(a["id"])) in allow
                or general and not Profile._restricted(profile, model_name, (kind, False, str(a["id"])))]
            if visible:
                result[binding] = visible
        return result


class IrActionsServer(models.Model):
    _inherit = "ir.actions.server"

    def run(self):
        # Las automatizaciones y tareas programadas corren con sudo y no se revisan.
        if not self.env.su:
            for action in self:
                self.env["soles.access.profile"]._check_action(action)
        return super().run()


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    def _postprocess_access_rights(self, tree):
        """Un botón permitido en el rol se muestra aunque Odoo lo reserve a otro grupo."""
        profile = None if self.env.su else self.env["soles.access.profile"]._get()
        if profile and any(screen["allow"] for screen in profile["screens"].values()):
            model = tree.get("model_access_rights")
            for node, model_name in list(self.env["soles.access.element"]._walk_buttons(tree, model)):
                key = ("button", node.get("type"), node.get("name"))
                if key in profile["screens"].get(model_name, {}).get("allow", ()):
                    node.attrib.pop("__groups_key__", None)
        return super()._postprocess_access_rights(tree)


class IrRule(models.Model):
    _inherit = "ir.rule"

    @api.model
    def _compute_domain(self, model_name, mode="read"):
        """«Qué registros ve» sustituye a las reglas por grupo de Odoo (propios o todos).

        Las reglas generales, como la de empresa, se respetan siempre.
        """
        scope = None
        if not self.env.su and mode != "create":
            scope = self.env["soles.access.profile"]._scope_domain(model_name)
        if scope is None:
            return super()._compute_domain(model_name, mode)
        domains = [scope] if scope else []
        for parent, field in self.env[model_name]._inherits.items():
            if domain := self._compute_domain(parent, mode):
                domains.append([(field, "any", domain)])
        context = self._eval_context()
        for rule in self._get_rules(model_name, mode=mode).sudo().filtered(lambda r: not r.groups):
            domains.append(expression.normalize_domain(
                safe_eval(rule.domain_force, context) if rule.domain_force else []))
        return expression.AND(domains)


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _visible_menu_ids(self, debug=False):
        visible = super()._visible_menu_ids(debug)
        profile = self.env["soles.access.profile"]._get()
        if not profile or not profile["closed_menus"]:
            return visible
        closed = self.sudo().with_context(**{"ir.ui.menu.full_list": True}).search(
            [("id", "child_of", list(profile["closed_menus"]))])
        return visible - set(closed.ids)
