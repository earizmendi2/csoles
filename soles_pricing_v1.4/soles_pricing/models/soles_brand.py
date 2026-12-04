from odoo import fields, models


class SolesBrand(models.Model):
    _name = "soles.brand"
    _description = "Marca de producto"
    _order = "name"

    name = fields.Char("Marca", required=True, index=True)
    code = fields.Char("Código", help="Identificador externo opcional (para integraciones vía API).")
    active = fields.Boolean(default=True)
    product_tmpl_ids = fields.One2many("product.template", "soles_brand_id", string="Productos")
    product_count = fields.Integer(compute="_compute_product_count", string="# Productos")

    _sql_constraints = [
        ("name_uniq", "unique(name)", "Ya existe una marca con ese nombre."),
    ]

    def _compute_product_count(self):
        data = self.env["product.template"]._read_group(
            [("soles_brand_id", "in", self.ids)], ["soles_brand_id"], ["__count"]
        )
        counts = {brand.id: count for brand, count in data}
        for brand in self:
            brand.product_count = counts.get(brand.id, 0)
