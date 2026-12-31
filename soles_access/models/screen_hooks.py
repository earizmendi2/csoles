from lxml import etree

from odoo import api, models


class Base(models.AbstractModel):
    _inherit = "base"

    @api.model
    def get_view(self, view_id=None, view_type="form", **options):
        result = super().get_view(view_id, view_type, **options)
        if self.env.su or not result.get("arch"):
            return result
        Screen = self.env["soles.access.screen"]
        profile = Screen._profile()
        if profile is None:
            return result
        arch = etree.fromstring(result["arch"])
        # El cliente de Odoo ya entiende estos atributos.
        if not Screen._can("export", self._name, profile):
            arch.set("export_xlsx", "0")
            arch.set("soles_no_export", "1")
        if not Screen._can("import", self._name, profile):
            arch.set("import", "0")
        if not Screen._can("duplicate", self._name, profile):
            arch.set("duplicate", "0")
        if not Screen._can("archive", self._name, profile):
            arch.set("archivable", "0")
            arch.set("soles_no_archive", "1")
        if not Screen._can("cog", self._name, profile):
            arch.set("soles_no_cog", "1")
        screen = profile["screens"].get(self._name)
        readonly = bool(screen and screen["readonly"])
        if readonly:
            arch.set("soles_readonly", "1")
            for name in ("create", "edit", "delete", "quick_create", "group_create", "group_edit",
                         "group_delete", "records_draggable", "multi_edit"):
                arch.set(name, "0")
        if profile["screens"]:
            for node, model_name in list(
                    self.env["soles.access.element"]._walk_buttons(arch, self._name)):
                key = ("button", node.get("type"), node.get("name"))
                is_nav = "oe_stat_button" in (node.get("class") or "").split()
                restricted = Screen._restricted(profile, model_name, key, is_nav)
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

    def export_data(self, fields_to_export):
        if not self.env.su:
            self.env["soles.access.screen"]._require("export", self._name)
        return super().export_data(fields_to_export)

    @api.model
    def load(self, fields, data):
        # También lo usa el asistente de importación de Excel y CSV.
        if not self.env.su:
            self.env["soles.access.screen"]._require("import", self._name)
        return super().load(fields, data)


class IrActionsActions(models.Model):
    _inherit = "ir.actions.actions"

    @api.model
    def get_bindings(self, model_name):
        bindings = super().get_bindings(model_name)
        Screen = self.env["soles.access.screen"]
        profile = None if self.env.su else Screen._profile()
        if profile is None:
            return bindings
        allow = profile["screens"].get(model_name, {}).get("allow", ())
        result = {}
        for binding, actions in bindings.items():
            kind = "report" if binding == "report" else "action"
            general = Screen._can("print" if kind == "report" else "actions", model_name)
            visible = [
                a for a in actions if (kind, False, str(a["id"])) in allow
                or general and not Screen._restricted(profile, model_name, (kind, False, str(a["id"])))]
            if visible:
                result[binding] = visible
        return result


class IrActionsServer(models.Model):
    _inherit = "ir.actions.server"

    def run(self):
        # Las automatizaciones y tareas programadas corren con sudo y no se revisan.
        if not self.env.su:
            for action in self:
                self.env["soles.access.screen"]._check_action(action)
        return super().run()


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    def _postprocess_access_rights(self, tree):
        """Un botón permitido en el rol se muestra aunque Odoo lo reserve a otro grupo."""
        profile = None if self.env.su else self.env["soles.access.screen"]._profile()
        if profile and any(screen["allow"] for screen in profile["screens"].values()):
            model = tree.get("model_access_rights")
            for node, model_name in list(self.env["soles.access.element"]._walk_buttons(tree, model)):
                key = ("button", node.get("type"), node.get("name"))
                if key in profile["screens"].get(model_name, {}).get("allow", ()):
                    node.attrib.pop("__groups_key__", None)
        return super()._postprocess_access_rights(tree)
