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
