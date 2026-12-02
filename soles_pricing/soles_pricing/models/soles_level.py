from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

APPLIES_ON = [
    ("all", "Todos los productos"),
    ("category", "Categoría / subcategoría"),
    ("brand", "Marca"),
    ("product", "SKU"),
]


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
    _order = "level_id, applies_on desc, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    level_id = fields.Many2one("soles.customer.level", string="Nivel", required=True,
                               ondelete="cascade", index=True, tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    applies_on = fields.Selection(APPLIES_ON, string="Aplica a", required=True,
                                  default="category", tracking=True)
    categ_id = fields.Many2one("product.category", string="Categoría", tracking=True,
                               help="Incluye todas sus subcategorías.")
    brand_id = fields.Many2one("soles.brand", string="Marca", tracking=True)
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
    specificity = fields.Integer(compute="_compute_specificity", store=True,
                                 help="Prioridad técnica: mayor número = regla más particular.")

    @api.depends("applies_on", "categ_id", "brand_id", "product_id", "level_id",
                 "discount_min", "discount_max")
    def _compute_name(self):
        for rule in self:
            target = {
                "all": _("Todos"),
                "category": rule.categ_id.display_name or "",
                "brand": rule.brand_id.display_name or "",
                "product": rule.product_id.display_name or "",
            }.get(rule.applies_on, "")
            rule.name = "%s · %s (%s%% – %s%%)" % (
                rule.level_id.name or "", target,
                f"{rule.discount_min:g}", f"{rule.discount_max:g}",
            )

    @api.depends("applies_on", "categ_id", "categ_id.parent_path")
    def _compute_specificity(self):
        for rule in self:
            rule.specificity = self._soles_specificity(rule.applies_on, rule.categ_id)

    @api.model
    def _soles_specificity(self, applies_on, categ=None):
        if applies_on == "product":
            return 4000
        if applies_on == "brand":
            return 3000
        if applies_on == "category":
            depth = (categ.parent_path or "").count("/") if categ else 0
            return 1000 + depth
        return 0

    @api.constrains("applies_on", "categ_id", "brand_id", "product_id")
    def _check_target(self):
        for rule in self:
            if rule.applies_on == "category" and not rule.categ_id:
                raise ValidationError(_("Indica la categoría de la regla."))
            if rule.applies_on == "brand" and not rule.brand_id:
                raise ValidationError(_("Indica la marca de la regla."))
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
        if self.applies_on == "category":
            categ_path = product.categ_id.parent_path or ""
            return bool(self.categ_id) and categ_path.startswith(self.categ_id.parent_path or "\0")
        return False
