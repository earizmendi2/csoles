from odoo import models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _soles_is_approval_exempt(self):
        # Los pedidos del eCommerce usan el descuento web de la regla, sin vendedor.
        return bool(self.website_id) or super()._soles_is_approval_exempt()


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _soles_channel(self):
        return "web" if self.order_id.website_id else super()._soles_channel()
