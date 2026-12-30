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
        if profile["hidden"]:
            buttons = list(self.env["soles.access.element"]._walk_buttons(arch, self._name))
            for node, model_name in buttons:
                key = ("button", node.get("type"), node.get("name"))
                if key not in profile["hidden"].get(model_name, {}):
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
        if self.env.su or Screen._profile() is None:
            return bindings
        result = {}
        for binding, actions in bindings.items():
            kind = "report" if binding == "report" else "action"
            if not Screen._can("print" if kind == "report" else "actions", model_name):
                continue
            visible = [a for a in actions if Screen._hidden(model_name, kind, a["id"]) is None]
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
