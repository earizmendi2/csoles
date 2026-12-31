from odoo import _, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    soles_access_auto_new_users = fields.Boolean(
        "Asignar rol a usuarios nuevos", config_parameter="soles_access.auto_new_users",
        help="Al ligar un usuario que nunca ha entrado con su empleado, recibe el rol de su puesto.")
    soles_access_usage_days = fields.Integer(
        "Días para revisar el uso", config_parameter="soles_access.usage_days", default=180)

    def action_soles_clean_template(self):
        """Deja la plantilla de usuario nuevo solo con lo básico."""
        self.env["res.users"]._soles_require_manager()
        template = self.env.ref("base.default_user").sudo().with_context(active_test=False)
        self.env["soles.access.snapshot"].sudo().create({
            "user_id": template.id, "group_ids": [(6, 0, template.groups_id.ids)],
            "reason": _("Antes de limpiar la plantilla de usuario nuevo"),
        })
        base = self.env["soles.access.tools"]._closure(self.env.ref("base.group_user"))
        template._soles_write_groups(base)
        self.env["soles.access.log"]._add(
            "config", _("Se limpió la plantilla de usuario nuevo."), template)
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"type": "success", "message": _("La plantilla quedó solo con acceso básico.")},
        }
