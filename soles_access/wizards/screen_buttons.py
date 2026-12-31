from odoo import api, fields, models


class SolesAccessScreenButtons(models.TransientModel):
    _name = "soles.access.screen.buttons"
    _description = "Bloquear botones de una pantalla"

    model_id = fields.Many2one("ir.model", "Pantalla", required=True, ondelete="cascade")
    role_id = fields.Many2one("soles.access.role", "Rol", required=True, ondelete="cascade")
    blocked_ids = fields.Many2many(
        "soles.access.element", string="Botones bloqueados", compute="_compute_blocked_ids",
        store=True, readonly=False, domain="[('model_id', '=', model_id)]")

    def _screen(self):
        return self.role_id.screen_ids.filtered(lambda s: s.model_id == self.model_id)

    @api.depends("role_id", "model_id")
    def _compute_blocked_ids(self):
        for rec in self:
            rec.blocked_ids = rec._screen().blocked_ids

    def action_apply(self):
        self.ensure_one()
        screen = self._screen() or self.env["soles.access.screen"].create(
            {"role_id": self.role_id.id, "model_id": self.model_id.id})
        screen.blocked_ids = self.blocked_ids
        screen._prune()
        return {"type": "ir.actions.act_window_close"}
