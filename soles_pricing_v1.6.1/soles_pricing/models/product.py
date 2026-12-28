from odoo import api, fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    soles_brand_id = fields.Many2one("soles.brand", string="Marca", index=True, tracking=True)
    soles_product_type_id = fields.Many2one("soles.product.type", string="Tipo de producto",
                                            index=True, tracking=True)
    soles_currency_id = fields.Many2one(
        "res.currency", string="Moneda de precio de lista",
        compute="_compute_soles_currency_id",
    )
    soles_list_price = fields.Monetary(
        "Precio de lista USD", currency_field="soles_currency_id",
        tracking=True,
        help="Precio de lista sobre el que se calculan niveles, rangos y excepciones. "
             "Si se deja en cero se usa el Precio de venta del producto convertido a USD.",
    )

    @api.depends_context("company")
    def _compute_soles_currency_id(self):
        currency = self.env["soles.pricing.engine"]._soles_currency()
        for template in self:
            template.soles_currency_id = currency


class ProductProduct(models.Model):
    _inherit = "product.product"

    soles_brand_id = fields.Many2one(related="product_tmpl_id.soles_brand_id", store=True, readonly=False)
    soles_product_type_id = fields.Many2one(related="product_tmpl_id.soles_product_type_id", store=True,
                                            readonly=False)
