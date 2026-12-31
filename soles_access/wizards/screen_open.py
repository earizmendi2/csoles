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
            self.env["soles.access.element"]._scan(screen.model)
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
            target.write({
                **{name: source[name] for name in denies}, "mode": source.mode,
                "hide_element_ids": [(6, 0, source.hide_element_ids.ids)],
                "allow_element_ids": [(6, 0, source.allow_element_ids.ids)]})
        return {"type": "ir.actions.act_window_close"}
