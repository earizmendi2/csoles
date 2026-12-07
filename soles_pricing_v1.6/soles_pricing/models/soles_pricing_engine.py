from datetime import timedelta

import pytz

from odoo import _, api, fields, models
from odoo.tools import float_round

from .soles_level import get_priorities, specificity

SOURCES = [
    ("exception_fixed", "Excepción · precio fijo"),
    ("exception_percent", "Excepción · descuento"),
    ("level", "Nivel"),
    ("none", "Sin nivel"),
]


class SolesPricingEngine(models.AbstractModel):
    """Motor de precios de Soles.

    Orden de decisión para (cliente, producto):
      1. Excepción activa del cliente que cubra el SKU (la asignada más reciente).
      2. Nivel del cliente en la categoría del producto (o su nivel por defecto).
      3. Regla más particular del nivel: SKU > Marca > Subcategoría > Categoría > Todos.

    Todos los importes se calculan en USD (moneda de negociación) y se
    convierten a la moneda destino al final.
    """

    _name = "soles.pricing.engine"
    _description = "Motor de precios Soles"

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------
    @api.model
    def _soles_currency(self):
        code = self.env["ir.config_parameter"].sudo().get_param("soles_pricing.currency", "USD")
        currency = self.env["res.currency"].with_context(active_test=False).search(
            [("name", "=", code)], limit=1)
        return currency or self.env.company.currency_id

    @api.model
    def _soles_list_price(self, product, date=None, company=None):
        """Precio de lista en USD del producto (variante)."""
        company = company or self.env.company
        usd = self._soles_currency()
        template = product.product_tmpl_id
        if template.soles_list_price:
            return template.soles_list_price
        return company.currency_id._convert(
            product.lst_price, usd, company, date or fields.Date.context_today(self), round=False)

    @api.model
    def _soles_find_exception(self, partner, product, date):
        exceptions = self.env["soles.partner.exception"].sudo().search([
            ("partner_id", "=", partner.commercial_partner_id.id),
            ("state", "=", "active"),
        ], order="date_assigned desc, id desc")
        for exc in exceptions:
            if exc._soles_matches(product, date):
                return exc
        return exceptions.browse()

    @api.model
    def _soles_find_level_rule(self, level, product, date):
        if not level:
            return self.env["soles.level.rule"]
        rules = level.sudo().rule_ids.filtered("active")
        candidates = rules.filtered(lambda r: r._soles_matches(product, date))
        if not candidates:
            return self.env["soles.level.rule"]
        priorities = get_priorities(self.env)
        return candidates.sorted(
            lambda r: (specificity(r.applies_on, r.categ_id, priorities), r.id), reverse=True)[:1]

    # ------------------------------------------------------------------
    # Tiempos (calendario / laborales)
    # ------------------------------------------------------------------
    @api.model
    def _soles_time_basis(self):
        return self.env["ir.config_parameter"].sudo().get_param("soles_pricing.time_basis", "calendar")

    @api.model
    def _soles_calendar(self):
        icp = self.env["ir.config_parameter"].sudo()
        cal_id = icp.get_param("soles_pricing.calendar_id")
        calendar = self.env["resource.calendar"].sudo().browse(int(cal_id)).exists() if cal_id else None
        return calendar or self.env.company.resource_calendar_id.sudo()

    @api.model
    def _soles_hours_between(self, start, end):
        """(horas de calendario, horas laborales) entre dos fechas UTC sin zona."""
        if not start or not end or end <= start:
            return 0.0, 0.0
        cal_hours = (end - start).total_seconds() / 3600.0
        work_hours = 0.0
        calendar = self._soles_calendar()
        if calendar:
            work_hours = calendar.get_work_hours_count(
                start.replace(tzinfo=pytz.utc), end.replace(tzinfo=pytz.utc), compute_leaves=True)
        return round(cal_hours, 4), round(work_hours, 4)

    @api.model
    def _soles_deadline(self, start, hours):
        """Fecha límite sumando `hours` en la base configurada (calendario o laborales)."""
        if not hours:
            return False
        if self._soles_time_basis() == "working":
            calendar = self._soles_calendar()
            if calendar:
                deadline = calendar.plan_hours(hours, start, compute_leaves=True)
                if deadline:
                    return deadline.replace(tzinfo=None) if deadline.tzinfo else deadline
        return start + timedelta(hours=hours)

    # ------------------------------------------------------------------
    # Cálculo principal
    # ------------------------------------------------------------------
    @api.model
    def _soles_compute(self, partner, product, quantity=1.0, date=None, channel="sale",
                       currency=None, company=None):
        """Calcula el precio Soles.

        :param channel: 'sale' (cotización con vendedor) o 'web' (eCommerce)
        :return: dict con importes ya convertidos a `currency`.
        """
        company = company or self.env.company
        date = date or fields.Datetime.now()
        usd = self._soles_currency()
        currency = currency or usd
        product = product.sudo()
        partner = partner.sudo().commercial_partner_id if partner else partner
        list_price = self._soles_list_price(product, date=date, company=company)

        res = {
            "currency": usd,
            "list_price": list_price,
            "base_price": list_price,
            "source": "none",
            "source_label": _("Sin nivel asignado"),
            "level": self.env["soles.customer.level"],
            "level_rule": self.env["soles.level.rule"],
            "exception": self.env["soles.partner.exception"],
            "discount_default": 0.0,
            "discount_min": 0.0,
            "discount_max": 0.0,
            "discount_web": 0.0,
            "max_equiv_discount": 0.0,
        }

        exception = self._soles_find_exception(partner, product, date) if partner else None
        if exception and (channel != "web" or exception.discount_web_allowed):
            res["exception"] = exception
            if exception.exception_type == "fixed":
                fixed = exception.currency_id._convert(exception.fixed_price, usd, company, date, round=False)
                equiv = (1 - fixed / list_price) * 100 if list_price else 0.0
                res.update({
                    "source": "exception_fixed",
                    "source_label": _("Excepción cliente · precio fijo SKU"),
                    "base_price": fixed,
                    "max_equiv_discount": max(equiv, 0.0),
                })
            else:
                target = {
                    "product": _("SKU"),
                    "brand": _("marca %s", exception.brand_id.name),
                    "product_type": _("tipo %s", exception.product_type_id.name),
                    "category": _("categoría %s", exception.categ_id.name),
                }[exception.applies_on]
                res.update({
                    "source": "exception_percent",
                    "source_label": _("Excepción cliente · %s", target),
                    "discount_default": exception.discount,
                    "discount_min": exception.discount,
                    "discount_max": exception.discount,
                    "discount_web": exception.discount,
                    "max_equiv_discount": exception.discount,
                })
        elif partner and (channel != "web" or partner.soles_web_level_enabled):
            level, assignment = partner._soles_level_for_category(product.categ_id)
            rule = self._soles_find_level_rule(level, product, date)
            if level:
                res["level"] = level
                origin = assignment.categ_id.name if assignment else _("por defecto")
                if rule:
                    target = {
                        "all": _("general"),
                        "category": rule.categ_id.name,
                        "brand": _("marca %s", rule.brand_id.name),
                        "product_type": _("tipo %s", rule.product_type_id.name),
                        "product": _("SKU"),
                    }[rule.applies_on]
                    res.update({
                        "source": "level",
                        "source_label": _("Nivel %(level)s (%(origin)s) · regla %(target)s",
                                          level=level.name, origin=origin, target=target),
                        "level_rule": rule,
                        "discount_default": rule.discount_default,
                        "discount_min": rule.discount_min,
                        "discount_max": rule.discount_max,
                        "discount_web": rule.discount_web,
                        "max_equiv_discount": rule.discount_max,
                    })
                else:
                    res.update({
                        "source": "level",
                        "source_label": _("Nivel %(level)s (%(origin)s) · sin regla", level=level.name,
                                          origin=origin),
                    })

        if channel == "web":
            if res["source"] == "exception_fixed":
                web_price = res["base_price"]
            else:
                web_price = list_price * (1 - res["discount_web"] / 100.0)
        else:
            web_price = res["base_price"] * (1 - res["discount_default"] / 100.0)
        res["net_price"] = web_price

        if currency != usd:
            for key in ("list_price", "base_price", "net_price"):
                res[key] = usd._convert(res[key], currency, company, date, round=False)
            res["currency"] = currency
        return res

    # ------------------------------------------------------------------
    # API externa
    # ------------------------------------------------------------------
    @api.model
    def api_get_price(self, partner_id, product_ids, quantity=1.0, channel="sale",
                      currency=None, date=None):
        """Precio Soles de uno o varios SKUs para un cliente.

        :param int partner_id: cliente
        :param product_ids: id o lista de ids de product.product
        :param str channel: 'sale' (vendedor) o 'web' (eCommerce)
        :param currency: código ISO (ej. 'MXN') o id; default USD
        :param date: 'YYYY-MM-DD HH:MM:SS' (default: ahora)
        :return: lista de dicts serializables
        """
        if isinstance(product_ids, int):
            product_ids = [product_ids]
        partner = self.env["res.partner"].browse(partner_id).exists()
        products = self.env["product.product"].browse(product_ids).exists()
        cur = self._soles_currency()
        if currency:
            cur = self.env["res.currency"].browse(currency) if isinstance(currency, int) else \
                self.env["res.currency"].with_context(active_test=False).search([("name", "=", currency)], limit=1)
        dt = fields.Datetime.to_datetime(date) if date else fields.Datetime.now()
        out = []
        for product in products:
            r = self._soles_compute(partner, product, quantity, dt, channel, cur)
            out.append({
                "product_id": product.id,
                "sku": product.default_code or False,
                "currency": r["currency"].name,
                "list_price": float_round(r["list_price"], precision_digits=r["currency"].decimal_places),
                "base_price": float_round(r["base_price"], precision_digits=r["currency"].decimal_places),
                "net_price": float_round(r["net_price"], precision_digits=r["currency"].decimal_places),
                "source": r["source"],
                "source_label": r["source_label"],
                "level_id": r["level"].id or False,
                "level": r["level"].name or False,
                "level_rule_id": r["level_rule"].id or False,
                "exception_id": r["exception"].id or False,
                "discount_default": r["discount_default"],
                "discount_min": r["discount_min"],
                "discount_max": r["discount_max"],
                "discount_web": r["discount_web"],
                "max_equiv_discount": round(r["max_equiv_discount"], 4),
            })
        return out
