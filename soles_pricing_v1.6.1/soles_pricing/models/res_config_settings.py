from odoo import _, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    soles_priority_brand = fields.Integer(
        "Prioridad Marca", config_parameter="soles_pricing.priority_brand", default=30)
    soles_priority_product_type = fields.Integer(
        "Prioridad Tipo de producto", config_parameter="soles_pricing.priority_product_type", default=20)
    soles_priority_category = fields.Integer(
        "Prioridad Categoría", config_parameter="soles_pricing.priority_category", default=10)
    soles_auto_request_approval = fields.Boolean(
        "Enviar a aprobación sin confirmación", config_parameter="soles_pricing.auto_request_approval",
        default=False)

    soles_time_basis = fields.Selection([
        ("calendar", "Horas de calendario"),
        ("working", "Horas laborales"),
    ], string="Medir tiempos en", config_parameter="soles_pricing.time_basis", default="calendar")
    soles_calendar_id = fields.Many2one(
        "resource.calendar", string="Horario laboral",
        help="Horario para contar horas laborales. Vacío = horario de la compañía.")

    soles_new_partner_level_id = fields.Many2one(
        "soles.customer.level", string="Nivel para clientes nuevos",
        help="Todo cliente nuevo (manual, eCommerce, importación o API) entra con este nivel por defecto.")
    soles_new_partner_web_level = fields.Boolean(
        "Aplicar también en eCommerce", config_parameter="soles_pricing.new_partner_web_level", default=True)

    def get_values(self):
        res = super().get_values()
        lvl_id = self.env["ir.config_parameter"].sudo().get_param("soles_pricing.new_partner_level_id")
        lvl = self.env["soles.customer.level"].browse(int(lvl_id)).exists() if lvl_id else False
        res["soles_new_partner_level_id"] = lvl.id if lvl else False
        users = self._soles_override_group().users.filtered(lambda u: not u.share and u.active)
        res["soles_price_override_user_ids"] = [(6, 0, users.ids)]
        cal_id = self.env["ir.config_parameter"].sudo().get_param("soles_pricing.calendar_id")
        calendar = self.env["resource.calendar"].browse(int(cal_id)).exists() if cal_id else False
        res["soles_calendar_id"] = calendar.id if calendar else False
        return res

    def set_values(self):
        super().set_values()
        self.env["ir.config_parameter"].sudo().set_param(
            "soles_pricing.calendar_id", self.soles_calendar_id.id or "")
        self.env["ir.config_parameter"].sudo().set_param(
            "soles_pricing.new_partner_level_id", self.soles_new_partner_level_id.id or "")
        group = self._soles_override_group()
        current = group.users.filtered(lambda u: not u.share and u.active)
        # Los Administradores de precios siempre conservan el permiso
        managers = self.env.ref("soles_pricing.group_soles_pricing_manager").sudo().users
        wanted = self.soles_price_override_user_ids | managers.filtered("active")
        if wanted != current:
            group.write({"users": [(3, u.id) for u in current - wanted] + [(4, u.id) for u in wanted - current]})

    soles_lock_price = fields.Boolean(
        "Bloquear el precio unitario en cotizaciones", config_parameter="soles_pricing.lock_price", default=True)
    soles_price_override_user_ids = fields.Many2many(
        "res.users", "soles_settings_override_user_rel", "settings_id", "user_id",
        string="Pueden cambiar el precio", domain=[("share", "=", False)],
        help="Pueden modificar precio unitario y descuento libremente, sin pasar por aprobación.")

    def _soles_override_group(self):
        return self.env.ref("soles_pricing.group_soles_price_override").sudo()

    def action_soles_assign_pricelist_all(self):
        count = self.env["res.partner"]._soles_assign_pricelist_to_all()
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"type": "success", "sticky": False,
                       "message": _("Lista de precios Soles asignada a %s contactos.", count)},
        }

    def action_soles_open_initial_level(self):
        return self.env["ir.actions.act_window"]._for_xml_id("soles_pricing.action_soles_initial_level_wizard")

    def action_soles_open_migration(self):
        return self.env["ir.actions.act_window"]._for_xml_id(
            "soles_pricing.action_soles_field_migration_wizard")
