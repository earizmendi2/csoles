from odoo import api, fields, models


class Website(models.Model):
    _inherit = "website"

    soles_hide_prices_public = fields.Boolean(
        "Ocultar precios a visitantes", default=True,
        help="Los visitantes sin sesión no ven precios ni pueden agregar al carrito "
             "(se muestra el texto de 'precio no disponible').")
    soles_require_approved_partner = fields.Boolean(
        "Solo partners aprobados ven precios", default=True,
        help="Un cliente con sesión que aún no está marcado como 'Partner aprobado' tampoco ve precios.")

    def write(self, vals):
        if vals.get("soles_hide_prices_public") or vals.get("soles_require_approved_partner"):
            vals = dict(vals, prevent_zero_price_sale=True)
        return super().write(vals)

    @api.model
    def _soles_setup_defaults(self):
        """Configuración inicial: lista dinámica disponible en el sitio y precio oculto."""
        pricelist = self.env["product.pricelist"]._soles_default_pricelist()
        websites = self.search([])
        for website in websites:
            if website.soles_hide_prices_public or website.soles_require_approved_partner:
                website.prevent_zero_price_sale = True
        if pricelist and not pricelist.website_id and len(websites) == 1:
            pricelist.website_id = websites

    def _soles_partner_can_see_prices(self, partner):
        self.ensure_one()
        if not partner:
            return not self.soles_hide_prices_public
        if self.soles_require_approved_partner and not partner.commercial_partner_id.soles_approved_partner:
            return False
        return True
