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

    def get_values(self):
        res = super().get_values()
        cal_id = self.env["ir.config_parameter"].sudo().get_param("soles_pricing.calendar_id")
        calendar = self.env["resource.calendar"].browse(int(cal_id)).exists() if cal_id else False
        res["soles_calendar_id"] = calendar.id if calendar else False
        return res

    def set_values(self):
        super().set_values()
        self.env["ir.config_parameter"].sudo().set_param(
            "soles_pricing.calendar_id", self.soles_calendar_id.id or "")

    def action_soles_assign_pricelist_all(self):
        count = self.env["res.partner"]._soles_assign_pricelist_to_all()
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"type": "success", "sticky": False,
                       "message": _("Lista de precios Soles asignada a %s contactos.", count)},
        }

    def action_soles_open_migration(self):
        return self.env["ir.actions.act_window"]._for_xml_id(
            "soles_pricing.action_soles_field_migration_wizard")
