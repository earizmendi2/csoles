from odoo import api, fields, models


class ProductPricelist(models.Model):
    _inherit = "product.pricelist"

    soles_dynamic = fields.Boolean(
        "Lista dinámica (Control de Precios)",
        help="Si está activo, los precios de esta lista los calcula Control de Precios "
             "(niveles por categoría + excepciones del cliente) en lugar de las reglas de la lista.")

    @api.model
    def _soles_default_pricelist(self):
        pricelist = self.env.ref("soles_pricing.pricelist_soles_dynamic", raise_if_not_found=False)
        if pricelist and pricelist.active:
            return pricelist
        return self.search([("soles_dynamic", "=", True)], limit=1)

    def _soles_get_context_partner(self):
        """Cliente para el que se calcula el precio. Se puede pasar en contexto
        `soles_partner_id`; el módulo de eCommerce lo extiende para tomar el usuario web."""
        partner_id = self.env.context.get("soles_partner_id")
        return self.env["res.partner"].browse(partner_id) if partner_id else self.env["res.partner"]

    def _soles_get_channel(self):
        return self.env.context.get("soles_channel", "sale")

    def _compute_price_rule(self, products, quantity, currency=None, uom=None, date=False,
                            compute_price=True, **kwargs):
        if not (self and self.soles_dynamic):
            return super()._compute_price_rule(products, quantity, currency=currency, uom=uom,
                                               date=date, compute_price=compute_price, **kwargs)
        self.ensure_one()
        currency = currency or self.currency_id or self.env.company.currency_id
        date = date or fields.Datetime.now()
        partner = self._soles_get_context_partner()
        channel = self._soles_get_channel()
        engine = self.env["soles.pricing.engine"]
        results = {}
        for product in products:
            if not compute_price:
                results[product.id] = (0.0, False)
                continue
            variant = product if product._name == "product.product" else product.product_variant_id
            if not variant:
                results[product.id] = (0.0, False)
                continue
            data = engine._soles_compute(partner, variant, quantity, date, channel, currency,
                                         self.company_id or self.env.company)
            price = self._soles_adjust_price(data, partner, channel)
            target_uom = uom or variant.uom_id
            if target_uom != variant.uom_id:
                price = variant.uom_id._compute_price(price, target_uom)
            results[product.id] = (price, False)
        return results

    def _soles_adjust_price(self, data, partner, channel):
        """Hook: precio final a devolver por la lista (eCommerce lo extiende)."""
        return data["net_price"]
