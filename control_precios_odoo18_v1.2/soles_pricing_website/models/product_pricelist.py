from odoo import models
from odoo.http import request


class ProductPricelist(models.Model):
    _inherit = "product.pricelist"

    def _soles_request_website(self):
        try:
            return request and getattr(request, "website", None)
        except RuntimeError:
            return None

    def _soles_get_context_partner(self):
        partner = super()._soles_get_context_partner()
        if partner:
            return partner
        if self._soles_request_website():
            user = self.env.user
            if not user._is_public():
                return user.partner_id
        return self.env["res.partner"]

    def _soles_get_channel(self):
        if "soles_channel" in self.env.context:
            return self.env.context["soles_channel"]
        return "web" if self._soles_request_website() else "sale"

    def _soles_adjust_price(self, data, partner, channel):
        price = super()._soles_adjust_price(data, partner, channel)
        website = self._soles_request_website()
        if channel == "web" and website and not website._soles_partner_can_see_prices(partner):
            return 0.0  # con prevent_zero_price_sale el sitio muestra "precio no disponible"
        return price
