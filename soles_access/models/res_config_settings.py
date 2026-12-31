from odoo import _, api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    soles_access_auto_new_users = fields.Boolean(
        "Asignar rol a usuarios nuevos", config_parameter="soles_access.auto_new_users",
        help="Al ligar un usuario que nunca ha entrado con su empleado, recibe el rol de su puesto.")
    soles_access_automatic_ids = fields.Many2many(
        "res.groups", string="Grupos que maneja Odoo solo",
        compute="_compute_soles_access_automatic_ids", inverse="_inverse_soles_access_automatic_ids",
        help="Los roles no los quitan ni los agregan.")

    @api.depends("company_id")
    def _compute_soles_access_automatic_ids(self):
        for rec in self:
            rec.soles_access_automatic_ids = self.env["soles.access.tools"]._automatic_groups()

    def _inverse_soles_access_automatic_ids(self):
        current = self.env["soles.access.tools"]._automatic_groups()
        for rec in self:
            wanted = rec.soles_access_automatic_ids.sudo()
            (current - wanted).write({"soles_automatic": False})
            (wanted - current).write({"soles_automatic": True})

    def action_soles_clean_template(self):
        """Deja la plantilla de usuario nuevo solo con lo básico."""
        self.env["res.users"]._soles_require_manager()
        template = self.env.ref("base.default_user").sudo().with_context(active_test=False)
        template._soles_backup(_("Antes de limpiar la plantilla de usuario nuevo"))
        base = self.env["soles.access.tools"]._closure(self.env.ref("base.group_user"))
        template._soles_write_groups(base)
        self.env["soles.access.log"]._add(
            "config", _("Se limpió la plantilla de usuario nuevo."), template)
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"type": "success", "message": _("La plantilla quedó solo con acceso básico.")},
        }
