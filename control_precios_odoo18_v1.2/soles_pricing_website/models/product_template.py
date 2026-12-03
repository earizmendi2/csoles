from odoo import models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    def _get_sales_prices(self, website):
        """Muestra el precio de lista tachado cuando el nivel/excepción da descuento."""
        res = super()._get_sales_prices(website)
        pricelist = website.pricelist_id
        if not pricelist.soles_dynamic:
            return res
        engine = self.env["soles.pricing.engine"]
        currency = website.currency_id
        fiscal_position = website.fiscal_position_id.sudo()
        for template in self:
            vals = res.get(template.id)
            if not vals or not vals.get("price_reduce") or "base_price" in vals:
                continue
            variant = template.product_variant_id
            if not variant:
                continue
            list_price = engine._soles_list_price(variant)
            list_price = engine._soles_currency()._convert(list_price, currency, website.company_id,
                                                           fields_today(self))
            product_taxes = template.sudo().taxes_id._filter_taxes_by_company(self.env.company)
            taxes = fiscal_position.map_tax(product_taxes)
            list_taxed = self._apply_taxes_to_price(list_price, currency, product_taxes, taxes, template,
                                                    website=website)
            if currency.compare_amounts(list_taxed, vals["price_reduce"]) == 1:
                vals["base_price"] = list_taxed
        return res

    def _get_additionnal_combination_info(self, product_or_template, quantity, date, website):
        info = super()._get_additionnal_combination_info(product_or_template, quantity, date, website)
        pricelist = website.pricelist_id
        if not pricelist.soles_dynamic or info.get("has_discounted_price") or not info.get("price"):
            return info
        variant = product_or_template if product_or_template._name == "product.product" \
            else product_or_template.product_variant_id
        if not variant:
            return info
        engine = self.env["soles.pricing.engine"]
        currency = website.currency_id
        list_price = engine._soles_currency()._convert(
            engine._soles_list_price(variant), currency, website.company_id, date)
        price = info["price"]
        # "price" puede venir ya con impuestos; comparamos antes de impuestos
        if info.get("prevent_zero_price_sale"):
            return info
        product_taxes = variant.sudo().taxes_id._filter_taxes_by_company(self.env.company)
        taxes = website.fiscal_position_id.sudo().map_tax(product_taxes)
        list_taxed = self._apply_taxes_to_price(list_price, currency, product_taxes, taxes,
                                                product_or_template, website=website)
        if currency.compare_amounts(list_taxed, price) == 1:
            info["list_price"] = list_taxed
            info["has_discounted_price"] = True
        return info


def fields_today(record):
    from odoo import fields
    return fields.Date.context_today(record)
