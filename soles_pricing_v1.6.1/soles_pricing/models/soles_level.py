from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

APPLIES_ON = [
    ("all", "Todos los productos"),
    ("category", "Categoría / subcategoría"),
    ("brand", "Marca"),
    ("product_type", "Tipo de producto"),
    ("product", "SKU"),
]

# Prioridad por defecto (mayor = más particular). Configurable en Ajustes › Control de Precios.
DEFAULT_PRIORITIES = {"brand": 30, "product_type": 20, "category": 10}


def get_priorities(env):
    icp = env["ir.config_parameter"].sudo()
    res = {}
    for key, default in DEFAULT_PRIORITIES.items():
        try:
            res[key] = int(icp.get_param(f"soles_pricing.priority_{key}", default))
        except (TypeError, ValueError):
            res[key] = default
    return res


def specificity(applies_on, categ, priorities):
    """Número de prioridad: SKU siempre gana; luego según configuración.
    Dentro de categorías gana la más profunda (subcategoría)."""
    if applies_on == "product":
        return 1_000_000
    if applies_on == "category":
        depth = (categ.parent_path or "").count("/") if categ else 0
        return priorities["category"] * 100 + depth
    if applies_on in ("brand", "product_type"):
        return priorities[applies_on] * 100 + 99
    return 0


class SolesCustomerLevel(models.Model):
    _name = "soles.customer.level"
    _description = "Nivel de cliente"
    _inherit = ["mail.thread"]
    _order = "sequence, id"

    name = fields.Char("Nivel", required=True, tracking=True)
    code = fields.Char("Código", help="Identificador para integraciones (ej. GOLD).")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    color = fields.Integer()
    description = fields.Text("Descripción")
    rule_ids = fields.One2many("soles.level.rule", "level_id", string="Reglas", copy=True)
    rule_count = fields.Integer(compute="_compute_rule_count")

    _sql_constraints = [
        ("name_uniq", "unique(name)", "Ya existe un nivel con ese nombre."),
    ]

    @api.depends("rule_ids")
    def _compute_rule_count(self):
        for level in self:
            level.rule_count = len(level.rule_ids)


class SolesLevelRule(models.Model):
    """Regla de descuento de un nivel.

    Prioridad (de lo particular a lo general):
    SKU > Marca > Subcategoría más profunda > Categoría > Todos los productos.
    Si dos reglas tienen la misma prioridad, gana la más reciente.
    Todos los porcentajes son sobre el precio de lista.
    """

    _name = "soles.level.rule"
    _description = "Regla de descuento por nivel"
    _inherit = ["mail.thread"]
    _order = "level_id, applies_on, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    level_id = fields.Many2one("soles.customer.level", string="Nivel", required=True,
                               ondelete="cascade", index=True, tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    applies_on = fields.Selection(APPLIES_ON, string="Aplica a", required=True,
                                  default="category", tracking=True)
    categ_id = fields.Many2one("product.category", string="Categoría", tracking=True,
                               help="Incluye todas sus subcategorías.")
    brand_id = fields.Many2one("soles.brand", string="Marca", tracking=True)
    product_type_id = fields.Many2one("soles.product.type", string="Tipo de producto", tracking=True)
    product_id = fields.Many2one("product.product", string="SKU", tracking=True)

    discount_min = fields.Float("Desc. mínimo %", digits="Discount", tracking=True)
    discount_max = fields.Float("Desc. máximo %", digits="Discount", tracking=True,
                                help="Tope que puede otorgar el vendedor sin aprobación.")
    discount_default = fields.Float("Desc. sugerido %", digits="Discount", tracking=True,
                                    help="Descuento que se propone automáticamente en la cotización.")
    discount_web = fields.Float("Desc. eCommerce %", digits="Discount", tracking=True,
                                help="Descuento que se aplica en la tienda en línea (sin vendedor).")
    date_start = fields.Datetime("Vigente desde")
    date_end = fields.Datetime("Vigente hasta")
    company_id = fields.Many2one("res.company", string="Compañía")
    specificity = fields.Integer(compute="_compute_specificity",
                                 help="Prioridad técnica: mayor número = regla más particular.")

    @api.depends("applies_on", "categ_id", "brand_id", "product_type_id", "product_id", "level_id",
                 "discount_min", "discount_max")
    def _compute_name(self):
        for rule in self:
            target = {
                "all": _("Todos"),
                "category": rule.categ_id.display_name or "",
                "brand": rule.brand_id.display_name or "",
                "product_type": rule.product_type_id.display_name or "",
                "product": rule.product_id.display_name or "",
            }.get(rule.applies_on, "")
            rule.name = "%s · %s (%s%% – %s%%)" % (
                rule.level_id.name or "", target,
                f"{rule.discount_min:g}", f"{rule.discount_max:g}",
            )

    @api.depends("applies_on", "categ_id", "categ_id.parent_path")
    def _compute_specificity(self):
        priorities = get_priorities(self.env)
        for rule in self:
            rule.specificity = specificity(rule.applies_on, rule.categ_id, priorities)

    @api.constrains("applies_on", "categ_id", "brand_id", "product_type_id", "product_id")
    def _check_target(self):
        for rule in self:
            if rule.applies_on == "category" and not rule.categ_id:
                raise ValidationError(_("Indica la categoría de la regla."))
            if rule.applies_on == "brand" and not rule.brand_id:
                raise ValidationError(_("Indica la marca de la regla."))
            if rule.applies_on == "product_type" and not rule.product_type_id:
                raise ValidationError(_("Indica el tipo de producto de la regla."))
            if rule.applies_on == "product" and not rule.product_id:
                raise ValidationError(_("Indica el SKU de la regla."))

    @api.constrains("discount_min", "discount_max", "discount_default", "discount_web")
    def _check_discounts(self):
        for rule in self:
            values = (rule.discount_min, rule.discount_max, rule.discount_default, rule.discount_web)
            if any(v < 0 or v > 100 for v in values):
                raise ValidationError(_("Los descuentos deben estar entre 0 y 100%."))
            if rule.discount_min > rule.discount_max:
                raise ValidationError(_("El descuento mínimo no puede ser mayor al máximo."))
            if not (rule.discount_min <= rule.discount_default <= rule.discount_max):
                raise ValidationError(_("El descuento sugerido debe estar dentro del rango mínimo – máximo."))

    @api.onchange("applies_on")
    def _onchange_applies_on(self):
        if self.applies_on != "category":
            self.categ_id = False
        if self.applies_on != "brand":
            self.brand_id = False
        if self.applies_on != "product_type":
            self.product_type_id = False
        if self.applies_on != "product":
            self.product_id = False

    def _soles_matches(self, product, date):
        """True si la regla aplica al producto (product.product) en la fecha."""
        self.ensure_one()
        if self.date_start and date and self.date_start > date:
            return False
        if self.date_end and date and self.date_end < date:
            return False
        if self.applies_on == "all":
            return True
        if self.applies_on == "product":
            return self.product_id == product
        if self.applies_on == "brand":
            return bool(product.product_tmpl_id.soles_brand_id) and \
                self.brand_id == product.product_tmpl_id.soles_brand_id
        if self.applies_on == "product_type":
            return bool(product.product_tmpl_id.soles_product_type_id) and \
                self.product_type_id == product.product_tmpl_id.soles_product_type_id
        if self.applies_on == "category":
            categ_path = product.categ_id.parent_path or ""
            return bool(self.categ_id) and categ_path.startswith(self.categ_id.parent_path or "\0")
        return False
