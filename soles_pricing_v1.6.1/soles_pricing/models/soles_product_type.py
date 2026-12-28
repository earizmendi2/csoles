from odoo import fields, models


class SolesProductType(models.Model):
    _name = "soles.product.type"
    _description = "Tipo de producto"
    _order = "name"

    name = fields.Char("Tipo de producto", required=True, index=True)
    code = fields.Char("Código", help="Identificador externo opcional (integraciones / migración).")
    active = fields.Boolean(default=True)
    product_tmpl_ids = fields.One2many("product.template", "soles_product_type_id", string="Productos")
    product_count = fields.Integer(compute="_compute_product_count", string="# Productos")

    _sql_constraints = [
        ("name_uniq", "unique(name)", "Ya existe un tipo de producto con ese nombre."),
    ]

    def _compute_product_count(self):
        data = self.env["product.template"]._read_group(
            [("soles_product_type_id", "in", self.ids)], ["soles_product_type_id"], ["__count"])
        counts = {t.id: c for t, c in data}
        for rec in self:
            rec.product_count = counts.get(rec.id, 0)
