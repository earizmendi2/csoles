from odoo import _, fields, models


class SolesAccessScreenOpen(models.TransientModel):
    _name = "soles.access.screen.open"
    _description = "Configurar una pantalla por rol"

    model_id = fields.Many2one(
        "ir.model", "Pantalla", required=True, ondelete="cascade",
        domain=[("transient", "=", False)])
    role_id = fields.Many2one("soles.access.role", "Rol", required=True, ondelete="cascade")

    def action_open(self):
        self.ensure_one()
        Screen = self.env["soles.access.screen"]
        screen = Screen.search(
            [("role_id", "=", self.role_id.id), ("model_id", "=", self.model_id.id)], limit=1)
        if screen:
            screen.action_refresh()
        else:
            screen = Screen.create({"role_id": self.role_id.id, "model_id": self.model_id.id})
        return {
            "type": "ir.actions.act_window", "res_model": "soles.access.screen",
            "res_id": screen.id, "view_mode": "form", "views": [(False, "form")],
            "name": _("%(m)s · %(r)s", m=self.model_id.name, r=self.role_id.name),
            "target": "new",
        }


class SolesAccessScreenCopy(models.TransientModel):
    _name = "soles.access.screen.copy"
    _description = "Copiar una pantalla a otros roles"

    screen_id = fields.Many2one("soles.access.screen", required=True, ondelete="cascade")
    role_ids = fields.Many2many("soles.access.role", string="Roles", required=True)

    def action_copy(self):
        source = self.screen_id
        Screen = self.env["soles.access.screen"]
        denies = [name for name in Screen._fields if name.startswith("deny_")]
        for role in self.role_ids - source.role_id:
            target = Screen.search(
                [("role_id", "=", role.id), ("model_id", "=", source.model_id.id)], limit=1)
            target = target or Screen.create({"role_id": role.id, "model_id": source.model_id.id})
            lines = {line.element_id: line for line in target.line_ids}
            commands = [
                (1, lines[line.element_id].id, {"hidden": line.hidden, "block": line.block})
                for line in source.line_ids if line.element_id in lines]
            target.write({**{name: source[name] for name in denies}, "line_ids": commands})
        return {"type": "ir.actions.act_window_close"}
