from odoo import api, fields, models, tools

from ..models.soles_pricing_engine import SOURCES


class SolesDiscountReport(models.Model):
    """Métricas de descuento por vendedor, nivel, categoría, marca y cliente.

    * "Desc. promedio %" = promedio simple por línea.
    * "Desc. ponderado %" = importe descontado / importe a precio de lista
      (las líneas grandes pesan más).
    * "Uso del rango %"  = qué parte del rango del nivel usó el vendedor.
    """

    _name = "soles.discount.report"
    _description = "Análisis de descuentos Soles"
    _auto = False
    _order = "date desc"

    date = fields.Datetime("Fecha", readonly=True)
    order_id = fields.Many2one("sale.order", "Cotización / pedido", readonly=True)
    order_state = fields.Selection([
        ("draft", "Cotización"), ("sent", "Cotización enviada"),
        ("sale", "Orden de venta"), ("cancel", "Cancelada"),
    ], string="Estado", readonly=True)
    partner_id = fields.Many2one("res.partner", "Cliente", readonly=True)
    user_id = fields.Many2one("res.users", "Vendedor", readonly=True)
    team_id = fields.Many2one("crm.team", "Equipo", readonly=True)
    company_id = fields.Many2one("res.company", "Compañía", readonly=True)
    currency_id = fields.Many2one("res.currency", "Moneda", readonly=True)
    product_id = fields.Many2one("product.product", "SKU", readonly=True)
    categ_id = fields.Many2one("product.category", "Categoría", readonly=True)
    brand_id = fields.Many2one("soles.brand", "Marca", readonly=True)
    product_type_id = fields.Many2one("soles.product.type", "Tipo de producto", readonly=True)
    approved_by_id = fields.Many2one("res.users", "Aprobó", readonly=True)
    authorized_by_id = fields.Many2one("res.users", "Autorizó por permiso", readonly=True)
    authorized = fields.Boolean("Autorizado por permiso", readonly=True)
    level_id = fields.Many2one("soles.customer.level", "Nivel del cliente", readonly=True)
    source = fields.Selection(SOURCES, string="Origen del precio", readonly=True)
    out_of_range = fields.Boolean("Fuera de rango", readonly=True)
    approved = fields.Boolean("Con aprobación", readonly=True)
    quantity = fields.Float("Cantidad", readonly=True)
    amount_list = fields.Monetary("Importe a lista", readonly=True)
    amount_net = fields.Monetary("Importe neto", readonly=True)
    discount_amount = fields.Monetary("Importe descontado", readonly=True)
    equiv_discount = fields.Float("Desc. promedio %", readonly=True, aggregator="avg", digits=(16, 2))
    weighted_discount = fields.Float("Desc. ponderado %", readonly=True, aggregator="sum", digits=(16, 2),
                                     help="Importe descontado / importe a lista.")
    max_allowed = fields.Float("Tope promedio %", readonly=True, aggregator="avg", digits=(16, 2))
    range_usage = fields.Float("Uso del rango %", readonly=True, aggregator="avg", digits=(16, 2))
    excess = fields.Float("Puntos fuera de rango", readonly=True, aggregator="avg", digits=(16, 2))
    line_count = fields.Integer("# Líneas", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                SELECT
                    l.id AS id,
                    o.date_order AS date,
                    o.id AS order_id,
                    o.state AS order_state,
                    o.partner_id AS partner_id,
                    o.user_id AS user_id,
                    o.team_id AS team_id,
                    o.company_id AS company_id,
                    o.currency_id AS currency_id,
                    l.product_id AS product_id,
                    pt.categ_id AS categ_id,
                    pt.soles_brand_id AS brand_id,
                    pt.soles_product_type_id AS product_type_id,
                    (SELECT st.decided_by_id FROM soles_approval_request_line rl
                       JOIN soles_approval_request r ON r.id = rl.request_id AND r.state = 'approved'
                       JOIN soles_approval_step st ON st.request_id = r.id AND st.state = 'approved'
                      WHERE rl.sale_line_id = l.id
                      ORDER BY r.id DESC, st.sequence DESC LIMIT 1) AS approved_by_id,
                    l.soles_level_id AS level_id,
                    l.soles_source AS source,
                    (COALESCE(l.soles_equiv_discount, 0) - COALESCE(l.soles_max_equiv_discount, 0)) > 0.005
                        AS out_of_range,
                    COALESCE(l.soles_approved_equiv, 0) > 0 AND l.soles_authorized_by_id IS NULL AS approved,
                    l.soles_authorized_by_id AS authorized_by_id,
                    l.soles_authorized_by_id IS NOT NULL AS authorized,
                    l.product_uom_qty AS quantity,
                    l.soles_amount_list AS amount_list,
                    l.price_subtotal AS amount_net,
                    l.soles_discount_amount AS discount_amount,
                    l.soles_equiv_discount AS equiv_discount,
                    l.soles_equiv_discount AS weighted_discount,
                    l.soles_max_equiv_discount AS max_allowed,
                    l.soles_range_usage AS range_usage,
                    GREATEST(l.soles_equiv_discount - l.soles_max_equiv_discount, 0) AS excess,
                    1 AS line_count
                FROM sale_order_line l
                JOIN sale_order o ON o.id = l.order_id
                LEFT JOIN product_product pp ON pp.id = l.product_id
                LEFT JOIN product_template pt ON pt.id = pp.product_tmpl_id
                WHERE l.soles_active IS TRUE
                  AND l.display_type IS NULL
            )
        """)

    @api.model
    def read_group(self, domain, fields, groupby, offset=0, limit=None, orderby=False, lazy=True):
        wants_weighted = any(f.split(":")[0] == "weighted_discount" for f in fields)
        extra = []
        if wants_weighted:
            for name in ("amount_list", "discount_amount"):
                if not any(f.split(":")[0] == name for f in fields):
                    extra.append(f"{name}:sum")
        result = super().read_group(domain, list(fields) + extra, groupby, offset=offset, limit=limit,
                                    orderby=orderby, lazy=lazy)
        if wants_weighted:
            for row in result:
                base = row.get("amount_list") or 0.0
                row["weighted_discount"] = (row.get("discount_amount") or 0.0) / base * 100.0 if base else 0.0
        return result
