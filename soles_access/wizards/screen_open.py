from odoo import fields, models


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
            self.env["soles.access.owner"]._scan(screen.model)
        else:
            screen = Screen.create({"role_id": self.role_id.id, "model_id": self.model_id.id})
        return screen._reopen()
