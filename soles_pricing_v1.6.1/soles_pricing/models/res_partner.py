from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ResPartner(models.Model):
    _inherit = "res.partner"

    soles_default_level_id = fields.Many2one(
        "soles.customer.level", string="Nivel por defecto", tracking=True,
        help="Nivel que aplica en las categorías que no tengan un nivel específico asignado.")
    soles_level_ids = fields.One2many("soles.partner.level", "partner_id",
                                      string="Niveles por categoría")
    soles_exception_ids = fields.One2many("soles.partner.exception", "partner_id",
                                          string="Excepciones de precio",
                                          domain=[("state", "in", ("draft", "active"))])
    soles_exception_count = fields.Integer(compute="_compute_soles_exception_count")
    user_has_groups_soles_manager = fields.Boolean(compute="_compute_user_has_groups_soles_manager")

    @api.depends_context("uid")
    def _compute_user_has_groups_soles_manager(self):
        value = self.env.user.has_group("soles_pricing.group_soles_pricing_manager")
        for partner in self:
            partner.user_has_groups_soles_manager = value
    soles_approved_partner = fields.Boolean(
        "Partner aprobado", tracking=True,
        help="Partner validado para comprar (portal / eCommerce B2B).")
    soles_web_level_enabled = fields.Boolean(
        "Aplicar nivel en eCommerce", default=True, tracking=True,
        help="Si está desactivado, en la tienda en línea el cliente ve el precio de lista "
             "(sus excepciones aplican según su propia configuración).")

    def _compute_soles_exception_count(self):
        data = self.env["soles.partner.exception"]._read_group(
            [("partner_id", "in", self.commercial_partner_id.ids), ("state", "=", "active")],
            ["partner_id"], ["__count"])
        counts = {p.id: c for p, c in data}
        for partner in self:
            partner.soles_exception_count = counts.get(partner.commercial_partner_id.id, 0)

    @api.model
    def _commercial_fields(self):
        return super()._commercial_fields() + ["soles_default_level_id", "soles_approved_partner",
                                               "soles_web_level_enabled"]

    def write(self, vals):
        res = super().write(vals)
        if vals.get("soles_default_level_id"):
            self._soles_ensure_pricelist()
        return res

    @api.model_create_multi
    def create(self, vals_list):
        icp = self.env["ir.config_parameter"].sudo()
        new_level = icp.get_param("soles_pricing.new_partner_level_id")
        if new_level and not self.env.context.get("soles_skip_initial_level"):
            level = self.env["soles.customer.level"].sudo().browse(int(new_level)).exists()
            if level:
                web = icp.get_param("soles_pricing.new_partner_web_level", "True") not in ("False", "0", "")
                for vals in vals_list:
                    # Los contactos de una empresa heredan el nivel de su empresa
                    if not vals.get("parent_id") and "soles_default_level_id" not in vals:
                        vals["soles_default_level_id"] = level.id
                        vals.setdefault("soles_web_level_enabled", web)
        partners = super().create(vals_list)
        partners.filtered("soles_default_level_id")._soles_ensure_pricelist()
        return partners

    def _soles_ensure_pricelist(self):
        """Asigna la lista de precios dinámica de Soles al cliente (y sus contactos)."""
        pricelist = self.env["product.pricelist"]._soles_default_pricelist()
        if not pricelist:
            return
        for partner in self.commercial_partner_id:
            targets = partner | partner.child_ids
            targets = targets.filtered(lambda p: p.property_product_pricelist != pricelist)
            if targets:
                targets.sudo().write({"property_product_pricelist": pricelist.id})

    @api.model
    def _soles_assign_pricelist_to_all(self):
        """Asigna la lista Soles a todos los contactos y la deja como predeterminada."""
        pricelist = self.env["product.pricelist"]._soles_default_pricelist()
        if not pricelist:
            return 0
        Partner = self.sudo().with_context(active_test=False)
        count = 0
        for company in self.env["res.company"].sudo().search([]):
            env_partner = Partner.with_company(company)
            partners = env_partner.search(["|", ("company_id", "=", False), ("company_id", "=", company.id)])
            partners = partners.filtered(lambda p: p.property_product_pricelist != pricelist)
            for start in range(0, len(partners), 1000):
                partners[start:start + 1000].write({"property_product_pricelist": pricelist.id})
            count += len(partners)
            # Contactos nuevos: predeterminado de la compañía
            self.env["ir.default"].sudo().set("res.partner", "property_product_pricelist", pricelist.id,
                                              company_id=company.id)
        return count

    # ------------------------------------------------------------------
    # Nivel inicial masivo
    # ------------------------------------------------------------------
    @api.model
    def _soles_initial_level_domain(self, target, only_without_level=True):
        domain = [("id", "not in", self.env["res.company"].sudo().search([]).partner_id.ids)]
        internal = self.env["res.users"].sudo().with_context(active_test=False).search(
            [("share", "=", False)]).partner_id
        domain.append(("id", "not in", internal.ids))
        if target == "companies":
            domain.append(("is_company", "=", True))
        elif target == "contacts":
            domain.append(("is_company", "=", False))
        if only_without_level:
            domain.append(("soles_default_level_id", "=", False))
        return domain

    @api.model
    def api_assign_initial_level(self, level, target="companies", only_without_level=True,
                                 apply_web=True, approve_ecommerce=False, run_now=False):
        """Asigna el mismo nivel por defecto a muchos clientes (en segundo plano).

        :param level: id, nombre o código del nivel
        :param target: 'companies' | 'contacts' | 'both'
        :param only_without_level: True = solo a quien no tiene nivel; False = a todos (reemplaza)
        :param apply_web: el nivel aplica también en eCommerce
        :param approve_ecommerce: marcar como partner aprobado para comprar en la tienda
        :return: {'job_id', 'state', 'total', 'updated'}
        """
        lvl = self._soles_resolve_ref("soles.customer.level", level)
        job = self.env["soles.level.assignment.job"].sudo().create({
            "level_id": lvl.id, "target": target, "only_without_level": only_without_level,
            "apply_web": apply_web, "approve_ecommerce": approve_ecommerce})
        if run_now:
            job.run_now()
        else:
            self.env.ref("soles_pricing.ir_cron_soles_level_assignment")._trigger()
        return {"job_id": job.id, "state": job.state, "total": job.total, "updated": job.updated}

    def _soles_level_for_category(self, categ):
        """Nivel del cliente para la categoría dada (categoría asignada más profunda)."""
        self.ensure_one()
        partner = self.commercial_partner_id
        path = categ.parent_path or ""
        best = self.env["soles.partner.level"]
        for assignment in partner.soles_level_ids:
            a_path = assignment.categ_id.parent_path or "\0"
            if path.startswith(a_path) and (not best or assignment.depth > best.depth):
                best = assignment
        if best:
            return best.level_id, best
        return partner.soles_default_level_id, best

    def action_soles_open_exceptions(self):
        self.ensure_one()
        partner = self.commercial_partner_id
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "soles_pricing.action_soles_partner_exception")
        action["domain"] = [("partner_id", "=", partner.id)]
        action["context"] = {"default_partner_id": partner.id, "active_test": False,
                             "search_default_filter_active_state": 1}
        return action

    def action_soles_new_exception(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Nueva excepción"),
            "res_model": "soles.partner.exception",
            "view_mode": "form",
            "target": "current",
            "context": {"default_partner_id": self.commercial_partner_id.id},
        }

    # ------------------------------------------------------------------
    # API externa
    # ------------------------------------------------------------------
    @api.model
    def _soles_resolve_ref(self, model, value, field="name"):
        """Acepta id (int) o nombre/código (str) y devuelve el registro."""
        Model = self.env[model]
        if not value:
            return Model
        if isinstance(value, int):
            rec = Model.browse(value).exists()
        else:
            domain = [(field, "=", value)]
            if "code" in Model._fields:
                domain = ["|", ("code", "=", value)] + domain
            rec = Model.search(domain, limit=1)
        if not rec:
            raise UserError(_("No se encontró %(model)s: %(value)s", model=model, value=value))
        return rec

    def api_set_levels(self, levels, default_level=None, replace=True):
        """Asigna niveles por categoría al cliente.

        :param levels: lista de dicts {'category': id | nombre completo, 'level': id | nombre | código}
            ej. [{'category': 'All / Módulos', 'level': 'Gold'}, {'category': 12, 'level': 'SILVER'}]
        :param default_level: nivel por defecto (id, nombre o código). None = no cambiar.
        :param replace: True elimina las asignaciones que no vengan en `levels`.
        :return: lista de asignaciones vigentes
        """
        for partner in self.commercial_partner_id:
            seen = self.env["soles.partner.level"]
            for item in levels or []:
                categ = self._soles_resolve_ref("product.category", item.get("category"), "complete_name")
                level = self._soles_resolve_ref("soles.customer.level", item.get("level"))
                current = partner.soles_level_ids.filtered(lambda l: l.categ_id == categ)
                if current:
                    if current.level_id != level:
                        current.write({"level_id": level.id})
                else:
                    current = self.env["soles.partner.level"].create({
                        "partner_id": partner.id, "categ_id": categ.id, "level_id": level.id})
                seen |= current
            if replace:
                (partner.soles_level_ids - seen).unlink()
            if default_level is not None:
                level = self._soles_resolve_ref("soles.customer.level", default_level) if default_level else False
                partner.soles_default_level_id = level
            partner._soles_ensure_pricelist()
        return self.api_get_levels()

    def api_get_levels(self):
        """Devuelve niveles y excepciones activas del cliente."""
        result = []
        for partner in self.commercial_partner_id:
            result.append({
                "partner_id": partner.id,
                "partner_name": partner.name,
                "default_level": partner.soles_default_level_id.name or False,
                "default_level_id": partner.soles_default_level_id.id or False,
                "levels": [{
                    "category_id": l.categ_id.id,
                    "category": l.categ_id.complete_name,
                    "level_id": l.level_id.id,
                    "level": l.level_id.name,
                } for l in partner.soles_level_ids],
                "exceptions": [{
                    "id": e.id,
                    "name": e.display_name,
                    "applies_on": e.applies_on,
                    "type": e.exception_type,
                    "discount": e.discount,
                    "fixed_price": e.fixed_price,
                    "product_ids": e.product_ids.ids,
                    "brand_id": e.brand_id.id or False,
                    "product_type_id": e.product_type_id.id or False,
                    "category_id": e.categ_id.id or False,
                    "excluded_product_ids": e.excluded_product_ids.ids,
                    "date_assigned": fields.Datetime.to_string(e.date_assigned),
                } for e in partner.soles_exception_ids.filtered(lambda e: e.state == "active")],
            })
        return result
