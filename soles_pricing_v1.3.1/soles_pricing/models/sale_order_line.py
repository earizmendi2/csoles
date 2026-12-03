from odoo import _, api, fields, models
from odoo.tools import float_compare

from .soles_pricing_engine import SOURCES

EPS = 0.005  # tolerancia en puntos porcentuales


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    soles_active = fields.Boolean("Precio Soles", copy=False, readonly=True)
    soles_source = fields.Selection(SOURCES, string="Origen del precio", copy=False, readonly=True)
    soles_source_label = fields.Char("Origen", copy=False, readonly=True)
    soles_level_id = fields.Many2one("soles.customer.level", string="Nivel", copy=False,
                                     readonly=True, index=True)
    soles_level_rule_id = fields.Many2one("soles.level.rule", string="Regla de nivel", copy=False,
                                          readonly=True)
    soles_exception_id = fields.Many2one("soles.partner.exception", string="Excepción", copy=False,
                                         readonly=True)
    soles_list_price = fields.Monetary("Precio lista", copy=False, readonly=True)
    soles_base_price = fields.Monetary("Precio pactado", copy=False, readonly=True,
                                       help="Precio de lista o precio fijo de la excepción.")
    soles_discount_default = fields.Float("Desc. sugerido", digits="Discount", copy=False, readonly=True)
    soles_discount_min = fields.Float("Desc. mín.", digits="Discount", copy=False, readonly=True)
    soles_discount_max = fields.Float("Desc. máx.", digits="Discount", copy=False, readonly=True)
    soles_max_equiv_discount = fields.Float(
        "Tope equivalente %", digits=(16, 4), copy=False, readonly=True,
        help="Descuento máximo permitido sin aprobación, expresado sobre el precio de lista.")
    soles_manual_discount = fields.Boolean("Descuento capturado por el vendedor", copy=False)
    soles_manual_product_id = fields.Many2one("product.product", copy=False)
    soles_approved_equiv = fields.Float(
        "Desc. aprobado %", digits=(16, 4), copy=False, readonly=True,
        help="Descuento equivalente autorizado por aprobación (0 = sin aprobación).")
    soles_frozen = fields.Boolean(copy=False, readonly=True,
                                  help="La foto de precios se congela al confirmar la venta.")

    # --- métricas (foto al vender) ---
    soles_range_display = fields.Char("Rango", compute="_compute_soles_metrics", store=True)
    soles_equiv_discount = fields.Float(
        "Desc. aplicado %", digits=(16, 2), compute="_compute_soles_metrics", store=True,
        aggregator="avg", help="Descuento total equivalente sobre el precio de lista.")
    soles_excess = fields.Float("Puntos fuera de rango", digits=(16, 2),
                                compute="_compute_soles_metrics", store=True, aggregator="max")
    soles_out_of_range = fields.Boolean("Fuera de rango", compute="_compute_soles_metrics", store=True)
    soles_below_min = fields.Boolean("Debajo del mínimo", compute="_compute_soles_metrics", store=True)
    soles_range_usage = fields.Float(
        "Uso del rango %", digits=(16, 2), compute="_compute_soles_metrics", store=True,
        aggregator="avg",
        help="Qué parte del rango de negociación usó el vendedor (aplicado / máximo).")
    soles_amount_list = fields.Monetary("Importe a precio lista", compute="_compute_soles_metrics",
                                        store=True)
    soles_discount_amount = fields.Monetary("Importe descontado", compute="_compute_soles_metrics",
                                            store=True)
    # No se almacenan: el reporte los toma del producto (evita recalcular el historial
    # de ventas cada vez que se cambia la marca / tipo / categoría de un producto).
    soles_brand_id = fields.Many2one(related="product_id.product_tmpl_id.soles_brand_id", string="Marca")
    soles_categ_id = fields.Many2one(related="product_id.categ_id", string="Categoría producto")
    soles_product_type_id = fields.Many2one(related="product_id.product_tmpl_id.soles_product_type_id",
                                            string="Tipo de producto")

    # ------------------------------------------------------------------
    # Motor
    # ------------------------------------------------------------------
    def _soles_is_soles_line(self):
        self.ensure_one()
        return bool(
            self.order_id.pricelist_id.soles_dynamic and self.product_id
            and not self.display_type and not self.combo_item_id
            and self.product_type != "combo"
        )

    def _soles_channel(self):
        return "sale"

    def _soles_refresh(self):
        engine = self.env["soles.pricing.engine"]
        for line in self:
            if line.soles_frozen:
                continue
            if not line._soles_is_soles_line():
                if line.soles_active:
                    line.with_context(soles_no_sync=True).update({"soles_active": False, "soles_source": False, "soles_source_label": False})
                continue
            order = line.order_id
            data = engine._soles_compute(
                order.partner_id, line.product_id, line.product_uom_qty or 1.0,
                order.date_order or fields.Datetime.now(), line._soles_channel(),
                line.currency_id or order.currency_id, line.company_id or self.env.company)
            factor = 1.0
            if line.product_uom and line.product_uom != line.product_id.uom_id:
                factor = line.product_id.uom_id._compute_price(1.0, line.product_uom)
            line.with_context(soles_no_sync=True).update({
                "soles_active": True,
                "soles_source": data["source"],
                "soles_source_label": data["source_label"],
                "soles_level_id": data["level"].id,
                "soles_level_rule_id": data["level_rule"].id,
                "soles_exception_id": data["exception"].id,
                "soles_list_price": data["list_price"] * factor,
                "soles_base_price": data["base_price"] * factor,
                "soles_discount_default": data["discount_web"] if line._soles_channel() == "web"
                and data["source"] != "exception_fixed" else data["discount_default"],
                "soles_discount_min": data["discount_min"],
                "soles_discount_max": data["discount_max"],
                "soles_max_equiv_discount": data["max_equiv_discount"],
            })

    @api.depends("product_id", "product_uom", "product_uom_qty")
    def _compute_price_unit(self):
        for line in self:
            if line.order_id:
                line._soles_refresh()
        return super()._compute_price_unit()

    def _get_display_price(self):
        if self._soles_is_soles_line() and not self.soles_frozen:
            # También lo llama _onchange_product_id directamente: refrescar siempre.
            self._soles_refresh()
            return self.soles_base_price
        return super()._get_display_price()

    @api.depends("product_id", "product_uom", "product_uom_qty")
    def _compute_discount(self):
        soles_lines = self.filtered(lambda l: l.order_id and l._soles_is_soles_line())
        super(SaleOrderLine, self - soles_lines)._compute_discount()
        reset = self.env.context.get("soles_reset_discount")
        for line in soles_lines:
            if line.soles_frozen:
                continue
            line._soles_refresh()
            if line._soles_has_manual_discount() and not reset:
                continue
            line.discount = line.soles_discount_default

    def _soles_has_manual_discount(self):
        self.ensure_one()
        return self.soles_manual_discount and self.soles_manual_product_id == self.product_id

    @api.onchange("discount")
    def _onchange_soles_discount(self):
        if self.soles_active:
            self.soles_manual_discount = True
            self.soles_manual_product_id = self.product_id

    # ------------------------------------------------------------------
    # Métricas
    # ------------------------------------------------------------------
    @api.depends("soles_active", "soles_list_price", "soles_max_equiv_discount", "soles_approved_equiv",
                 "soles_discount_min", "soles_discount_max", "soles_source", "price_unit", "discount",
                 "product_uom_qty", "price_subtotal")
    def _compute_soles_metrics(self):
        for line in self:
            if not line.soles_active or not line.soles_list_price:
                line.update({
                    "soles_range_display": False, "soles_equiv_discount": 0.0, "soles_excess": 0.0,
                    "soles_out_of_range": False, "soles_below_min": False, "soles_range_usage": 0.0,
                    "soles_amount_list": 0.0, "soles_discount_amount": 0.0,
                })
                continue
            qty = line.product_uom_qty
            if qty:
                net_unit = line.price_subtotal / qty
            else:
                net_unit = line.price_unit * (1 - (line.discount or 0.0) / 100.0)
            equiv = (1 - net_unit / line.soles_list_price) * 100.0
            allowed = max(line.soles_max_equiv_discount, line.soles_approved_equiv)
            excess = max(equiv - line.soles_max_equiv_discount, 0.0)
            out = float_compare(equiv, allowed + EPS, precision_digits=4) > 0
            if line.soles_source == "exception_fixed":
                range_display = _("Precio fijo (tope %s%%)") % f"{line.soles_max_equiv_discount:.2f}"
            else:
                range_display = f"{line.soles_discount_min:g}% – {line.soles_discount_max:g}%"
            usage = 0.0
            if line.soles_source == "level" and line.soles_discount_max:
                usage = equiv / line.soles_discount_max * 100.0
            line.update({
                "soles_range_display": range_display,
                "soles_equiv_discount": equiv,
                "soles_excess": excess if out else 0.0,
                "soles_out_of_range": out,
                "soles_below_min": line.soles_source == "level"
                and float_compare(equiv, line.soles_discount_min - EPS, precision_digits=4) < 0,
                "soles_range_usage": usage,
                "soles_amount_list": line.soles_list_price * qty,
                "soles_discount_amount": line.soles_list_price * qty - line.price_subtotal,
            })

    # ------------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------------
    def _soles_flag_manual(self):
        """Marca como manual el descuento que difiere del sugerido."""
        for line in self:
            if line.soles_active and not line.soles_frozen and float_compare(
                    line.discount, line.soles_discount_default, precision_digits=4) != 0:
                super(SaleOrderLine, line).write({
                    "soles_manual_discount": True,
                    "soles_manual_product_id": line.product_id.id,
                })

    @api.model_create_multi
    def create(self, vals_list):
        no_sync = self.env.context.get("soles_no_sync")
        lines = super(SaleOrderLine, self.with_context(soles_no_sync=True)).create(vals_list)
        lines = lines.with_context(soles_no_sync=no_sync)
        # price_unit / discount son precomputados: los campos del motor se fijan aquí.
        lines._soles_refresh()
        lines.filtered(lambda l: not l.soles_manual_discount)._soles_flag_manual()
        if not no_sync:
            lines.order_id._soles_sync_approval()
        return lines.with_env(self.env)

    def write(self, vals):
        res = super().write(vals)
        if "discount" in vals and "soles_manual_discount" not in vals:
            self._soles_flag_manual()
        if not self.env.context.get("soles_no_sync"):
            self.order_id._soles_sync_approval()
        return res

    def unlink(self):
        orders = self.order_id
        res = super().unlink()
        if not self.env.context.get("soles_no_sync"):
            orders.exists()._soles_sync_approval()
        return res

    def _soles_api_payload(self):
        return [{
            "line_id": l.id,
            "product_id": l.product_id.id,
            "sku": l.product_id.default_code or False,
            "quantity": l.product_uom_qty,
            "currency": l.currency_id.name,
            "list_price": l.soles_list_price,
            "base_price": l.soles_base_price,
            "price_unit": l.price_unit,
            "discount": l.discount,
            "source": l.soles_source or False,
            "source_label": l.soles_source_label or False,
            "level": l.soles_level_id.name or False,
            "discount_min": l.soles_discount_min,
            "discount_max": l.soles_discount_max,
            "max_equiv_discount": l.soles_max_equiv_discount,
            "equiv_discount": round(l.soles_equiv_discount, 4),
            "approved_equiv_discount": l.soles_approved_equiv,
            "out_of_range": l.soles_out_of_range,
            "excess_points": round(l.soles_excess, 4),
        } for l in self if l.soles_active]
