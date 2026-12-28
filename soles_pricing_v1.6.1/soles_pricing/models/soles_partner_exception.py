from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

EXC_APPLIES_ON = [
    ("product", "SKU / conjunto de SKUs"),
    ("brand", "Marca"),
    ("product_type", "Tipo de producto"),
    ("category", "Categoría / subcategoría"),
]


class SolesPartnerException(models.Model):
    """Excepción de precio negociada directamente con un cliente.

    * Descuento %: sobre SKU(s), marca o categoría (incluye subcategorías).
    * Precio fijo: solo sobre un SKU, en USD.

    Una excepción activa tiene prioridad sobre el nivel del cliente. Si dos
    excepciones activas cubren el mismo producto gana la asignada más
    recientemente; además, al activar una excepción se detectan los
    conflictos para que el usuario decida cuál gana.
    """

    _name = "soles.partner.exception"
    _description = "Excepción de precio por cliente"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_assigned desc, id desc"

    name = fields.Char("Referencia", compute="_compute_name", store=True)
    partner_id = fields.Many2one("res.partner", string="Cliente", required=True, index=True,
                                 tracking=True, ondelete="cascade")
    state = fields.Selection([
        ("draft", "Borrador"),
        ("active", "Activa"),
        ("replaced", "Reemplazada"),
        ("cancel", "Cancelada"),
    ], default="draft", required=True, tracking=True, copy=False, index=True)
    active = fields.Boolean(default=True, tracking=True)
    applies_on = fields.Selection(EXC_APPLIES_ON, string="Aplica a", required=True,
                                  default="product", tracking=True)
    product_ids = fields.Many2many("product.product", "soles_exception_product_rel",
                                   "exception_id", "product_id", string="SKUs")
    brand_id = fields.Many2one("soles.brand", string="Marca", tracking=True)
    product_type_id = fields.Many2one("soles.product.type", string="Tipo de producto", tracking=True)
    categ_id = fields.Many2one("product.category", string="Categoría", tracking=True)
    excluded_product_ids = fields.Many2many(
        "product.product", "soles_exception_excluded_rel", "exception_id", "product_id",
        string="SKUs excluidos",
        help="SKUs que quedaron fuera de esta excepción al resolver conflictos.")
    exception_type = fields.Selection([
        ("percent", "Descuento %"),
        ("fixed", "Precio fijo"),
    ], string="Tipo", required=True, default="percent", tracking=True)
    discount = fields.Float("Descuento %", digits="Discount", tracking=True)
    currency_id = fields.Many2one("res.currency", string="Moneda", required=True,
                                  default=lambda self: self.env["soles.pricing.engine"]._soles_currency(),
                                  readonly=True)
    fixed_price = fields.Monetary("Precio fijo", currency_field="currency_id", tracking=True)
    discount_web_allowed = fields.Boolean(
        "Aplica en eCommerce", default=True,
        help="Si está marcado, la excepción también aplica en la tienda en línea.")
    date_assigned = fields.Datetime("Fecha de asignación", copy=False, tracking=True, index=True,
                                    help="Se fija al activar. Ante conflictos gana la más reciente.")
    date_start = fields.Datetime("Vigente desde")
    date_end = fields.Datetime("Vigente hasta")
    assigned_by_id = fields.Many2one("res.users", string="Asignada por", copy=False, readonly=True)
    note = fields.Text("Notas / motivo de la negociación")
    product_count = fields.Integer("SKUs cubiertos", compute="_compute_product_count")

    # ------------------------------------------------------------------
    # Computes / constraints
    # ------------------------------------------------------------------
    @api.depends("partner_id", "applies_on", "product_ids", "brand_id", "product_type_id", "categ_id",
                 "exception_type", "discount", "fixed_price")
    def _compute_name(self):
        for exc in self:
            if exc.applies_on == "product":
                target = ", ".join(exc.product_ids[:3].mapped("default_code")
                                   or exc.product_ids[:3].mapped("name"))
                if len(exc.product_ids) > 3:
                    target += _(" y %s más", len(exc.product_ids) - 3)
            elif exc.applies_on == "brand":
                target = exc.brand_id.name or ""
            elif exc.applies_on == "product_type":
                target = exc.product_type_id.name or ""
            else:
                target = exc.categ_id.display_name or ""
            if exc.exception_type == "fixed":
                value = _("Precio fijo %s %s") % (exc.currency_id.symbol or "", f"{exc.fixed_price:,.2f}")
            else:
                value = f"{exc.discount:g}%"
            exc.name = f"{exc.partner_id.name or ''} · {target} · {value}"

    def _compute_product_count(self):
        for exc in self:
            exc.product_count = len(exc._soles_covered_products())

    @api.constrains("exception_type", "applies_on", "product_ids", "discount", "fixed_price",
                    "brand_id", "product_type_id", "categ_id")
    def _check_values(self):
        for exc in self:
            if exc.exception_type == "fixed":
                if exc.applies_on != "product":
                    raise ValidationError(_("El precio fijo solo puede asignarse a un SKU específico."))
                if len(exc.product_ids) != 1:
                    raise ValidationError(_("Una excepción de precio fijo debe tener exactamente un SKU. "
                                            "Crea una excepción por cada SKU."))
                if exc.fixed_price <= 0:
                    raise ValidationError(_("Indica un precio fijo mayor a cero."))
            else:
                if not (0 < exc.discount <= 100):
                    raise ValidationError(_("El descuento debe ser mayor a 0 y hasta 100%."))
            if exc.applies_on == "product" and not exc.product_ids:
                raise ValidationError(_("Selecciona al menos un SKU."))
            if exc.applies_on == "brand" and not exc.brand_id:
                raise ValidationError(_("Selecciona la marca."))
            if exc.applies_on == "product_type" and not exc.product_type_id:
                raise ValidationError(_("Selecciona el tipo de producto."))
            if exc.applies_on == "category" and not exc.categ_id:
                raise ValidationError(_("Selecciona la categoría."))

    @api.onchange("exception_type")
    def _onchange_exception_type(self):
        if self.exception_type == "fixed":
            self.applies_on = "product"

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            partner = self.env["res.partner"].browse(vals.get("partner_id"))
            if partner and partner.commercial_partner_id != partner:
                vals["partner_id"] = partner.commercial_partner_id.id
        return super().create(vals_list)

    def write(self, vals):
        protected = {"applies_on", "product_ids", "brand_id", "product_type_id", "categ_id", "exception_type",
                     "discount", "fixed_price", "partner_id"}
        if protected & set(vals) and not self.env.context.get("soles_resolving"):
            if any(exc.state in ("replaced", "cancel") for exc in self):
                raise UserError(_("No se puede modificar una excepción reemplazada o cancelada. "
                                  "Crea una nueva excepción."))
        value_changed = self.filtered(lambda e: e.state == "active") if (
            {"discount", "fixed_price"} & set(vals) and not self.env.context.get("soles_resolving")) else self.browse()
        res = super().write(vals)
        # Cambiar el valor pactado cuenta como una nueva asignación ("gana la más reciente").
        for exc in value_changed:
            exc.with_context(soles_resolving=True).write({
                "date_assigned": fields.Datetime.now(), "assigned_by_id": self.env.user.id})
            exc.partner_id.message_post(body=_("Excepción de precio actualizada: %s", exc.display_name))
        # Una excepción activa que se modifica se vuelve a validar contra conflictos.
        if protected & set(vals) and not self.env.context.get("soles_resolving"):
            for exc in self.filtered(lambda e: e.state == "active"):
                conflicts = exc._soles_find_conflicts()
                if conflicts:
                    raise UserError(_(
                        "El cambio genera conflicto con otras excepciones activas del cliente:\n%s\n\n"
                        "Cancela esta excepción y crea una nueva para resolver el conflicto.",
                        "\n".join("• %s (%s SKUs)" % (c["exception"].name, len(c["products"]))
                                  for c in conflicts)))
        return res

    # ------------------------------------------------------------------
    # Cobertura y conflictos
    # ------------------------------------------------------------------
    def _soles_base_products(self):
        """Productos cubiertos por el alcance, sin considerar exclusiones."""
        self.ensure_one()
        Product = self.env["product.product"].with_context(active_test=False)
        # _origin: también funciona con registros nuevos (simulación de conflictos vía API)
        if self.applies_on == "product":
            return self.product_ids._origin
        if self.applies_on == "brand":
            if not self.brand_id:
                return Product
            return Product.search([("product_tmpl_id.soles_brand_id", "=", self.brand_id._origin.id)])
        if self.applies_on == "product_type":
            if not self.product_type_id:
                return Product
            return Product.search([("product_tmpl_id.soles_product_type_id", "=",
                                    self.product_type_id._origin.id)])
        if self.applies_on == "category":
            if not self.categ_id:
                return Product
            return Product.search([("categ_id", "child_of", self.categ_id._origin.id)])
        return Product

    def _soles_covered_products(self):
        self.ensure_one()
        return self._soles_base_products() - self.excluded_product_ids._origin

    def _soles_matches(self, product, date):
        self.ensure_one()
        if self.date_start and date and self.date_start > date:
            return False
        if self.date_end and date and self.date_end < date:
            return False
        if product in self.excluded_product_ids:
            return False
        if self.applies_on == "product":
            return product in self.product_ids
        if self.applies_on == "brand":
            return bool(self.brand_id) and product.product_tmpl_id.soles_brand_id == self.brand_id
        if self.applies_on == "product_type":
            return bool(self.product_type_id) and \
                product.product_tmpl_id.soles_product_type_id == self.product_type_id
        if self.applies_on == "category":
            categ_path = product.categ_id.parent_path or ""
            return bool(self.categ_id) and categ_path.startswith(self.categ_id.parent_path or "\0")
        return False

    def _soles_dates_overlap(self, other):
        self.ensure_one()
        start_a, end_a = self.date_start, self.date_end
        start_b, end_b = other.date_start, other.date_end
        if end_a and start_b and end_a < start_b:
            return False
        if end_b and start_a and end_b < start_a:
            return False
        return True

    def _soles_find_conflicts(self):
        """Devuelve [{'exception': rec, 'products': product.product}] de las
        excepciones activas del mismo cliente que cubren SKUs en común."""
        self.ensure_one()
        partner = self.partner_id.commercial_partner_id
        others = self.search([
            ("partner_id", "=", partner.id),
            ("state", "=", "active"),
            ("id", "!=", self._origin.id or 0),
        ])
        mine = self._soles_covered_products()
        conflicts = []
        for other in others:
            if not self._soles_dates_overlap(other):
                continue
            common = mine & other._soles_covered_products()
            if common:
                conflicts.append({"exception": other, "products": common})
        return conflicts

    @api.model
    def _soles_remove_products(self, exc, products):
        """Quita `products` de la excepción `exc` (sin borrar su historial)."""
        exc = exc.with_context(soles_resolving=True)
        if exc.applies_on == "product":
            exc.write({"product_ids": [(3, p.id) for p in products]})
        else:
            exc.write({"excluded_product_ids": [(4, p.id) for p in products]})
        return exc

    def _soles_apply_resolution(self, resolutions):
        """Aplica la resolución de conflictos.

        :param resolutions: dict {id_excepcion_existente: 'new' | 'existing'}
        """
        self.ensure_one()
        for conflict in self._soles_find_conflicts():
            other = conflict["exception"]
            products = conflict["products"]
            winner = resolutions.get(other.id, "new")
            names = ", ".join(products[:10].mapped("display_name"))
            if winner == "new":
                if not (other._soles_covered_products() - products):
                    # Pierde todo su alcance: se archiva intacta para conservar el historial.
                    other.with_context(soles_resolving=True).write({"state": "replaced", "active": False})
                    other.message_post(body=_("Excepción reemplazada por completo por %s.", self.display_name))
                else:
                    self._soles_remove_products(other, products)
                    other.message_post(body=_(
                        "Reemplazada parcialmente por %(new)s en %(n)s SKU(s): %(names)s",
                        new=self.display_name, n=len(products), names=names))
            else:
                if not (self._soles_covered_products() - products):
                    raise UserError(_("Con la resolución elegida esta excepción ya no aplica a ningún SKU."))
                self._soles_remove_products(self, products)
                self.message_post(body=_(
                    "Se respetó la excepción existente %(old)s en %(n)s SKU(s): %(names)s",
                    old=other.display_name, n=len(products), names=names))
        if not self._soles_covered_products():
            raise UserError(_("Con la resolución elegida esta excepción ya no aplica a ningún SKU."))

    # ------------------------------------------------------------------
    # Acciones
    # ------------------------------------------------------------------
    def action_activate(self):
        """Activa la excepción. Si hay conflictos abre el asistente para decidir cuál gana."""
        self.ensure_one()
        if self.state != "draft":
            raise UserError(_("Solo se pueden activar excepciones en borrador."))
        conflicts = self._soles_find_conflicts()
        if conflicts:
            wizard = self.env["soles.exception.conflict.wizard"].create({
                "exception_id": self.id,
                "line_ids": [(0, 0, {
                    "existing_exception_id": c["exception"].id,
                    "product_ids": [(6, 0, c["products"].ids)],
                    "winner": "new",
                }) for c in conflicts],
            })
            return {
                "type": "ir.actions.act_window",
                "name": _("Conflicto de excepciones"),
                "res_model": "soles.exception.conflict.wizard",
                "res_id": wizard.id,
                "view_mode": "form",
                "target": "new",
            }
        self._soles_do_activate()
        return True

    def _soles_do_activate(self, resolutions=None):
        self.ensure_one()
        if resolutions is not None:
            self._soles_apply_resolution(resolutions)
        self.with_context(soles_resolving=True).write({
            "state": "active",
            "date_assigned": fields.Datetime.now(),
            "assigned_by_id": self.env.user.id,
        })
        self.partner_id._soles_ensure_pricelist()
        self.partner_id.message_post(body=_("Excepción de precio activada: %s", self.display_name))

    def action_cancel(self):
        for exc in self:
            exc.with_context(soles_resolving=True).write({"state": "cancel", "active": False})
        return True

    def action_draft(self):
        self.filtered(lambda e: e.state == "cancel").with_context(soles_resolving=True).write(
            {"state": "draft", "active": True})
        return True

    # ------------------------------------------------------------------
    # API externa (XML-RPC / JSON-RPC: execute_kw)
    # ------------------------------------------------------------------
    @api.model
    def _soles_api_conflicts_payload(self, conflicts):
        return [{
            "exception_id": c["exception"].id,
            "exception_name": c["exception"].display_name,
            "exception_date_assigned": fields.Datetime.to_string(c["exception"].date_assigned),
            "product_ids": c["products"].ids,
            "skus": c["products"].mapped("default_code"),
        } for c in conflicts]

    @api.model
    def api_check_conflicts(self, vals):
        """Simula una excepción y devuelve los conflictos sin guardar nada.

        :param dict vals: mismos campos que create()
        :return: lista de conflictos
        """
        record = self.new(vals)
        return self._soles_api_conflicts_payload(record._soles_find_conflicts())

    @api.model
    def api_create_exception(self, vals, resolution="new"):
        """Crea y activa una excepción en un solo paso.

        :param dict vals: campos de la excepción (partner_id, applies_on, product_ids,
            brand_id, categ_id, exception_type, discount, fixed_price, date_start,
            date_end, note, ...)
        :param resolution: qué hacer si hay conflictos:
            * 'new'      – gana la nueva (default; "gana la más reciente")
            * 'existing' – se respetan las existentes
            * 'error'    – no crea nada y devuelve los conflictos
            * dict {id_excepcion_existente: 'new'|'existing'} – decisión por excepción
        :return: dict {'id', 'state', 'conflicts', 'created'}
        """
        record = self.new(vals)
        conflicts = record._soles_find_conflicts()
        if conflicts and resolution == "error":
            return {"id": False, "state": False, "created": False,
                    "conflicts": self._soles_api_conflicts_payload(conflicts)}
        exc = self.create(vals)
        payload = self._soles_api_conflicts_payload(exc._soles_find_conflicts())
        exc.api_activate(resolution if resolution != "error" else "new")
        return {"id": exc.id, "state": exc.state, "created": True, "conflicts": payload}

    def api_activate(self, resolution="new"):
        """Activa excepciones en borrador resolviendo conflictos sin asistente.

        :param resolution: 'new', 'existing' o dict {id_existente: 'new'|'existing'}
        """
        for exc in self:
            if exc.state != "draft":
                continue
            conflicts = exc._soles_find_conflicts()
            if isinstance(resolution, dict):
                res_map = {int(k): v for k, v in resolution.items()}
            else:
                res_map = {c["exception"].id: resolution for c in conflicts}
            exc._soles_do_activate(res_map if conflicts else None)
        return True

    def api_cancel(self):
        return self.action_cancel()
