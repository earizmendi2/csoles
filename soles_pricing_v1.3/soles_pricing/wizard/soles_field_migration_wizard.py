from odoo import _, api, fields, models
from odoo.exceptions import UserError

TARGETS = [
    ("brand", "Marca (Control de Precios)"),
    ("product_type", "Tipo de producto (Control de Precios)"),
    ("category", "Categoría de producto (nativa de Odoo)"),
]
TARGET_FIELD = {"brand": "soles_brand_id", "product_type": "soles_product_type_id", "category": "categ_id"}
TARGET_MODEL = {"brand": "soles.brand", "product_type": "soles.product.type", "category": "product.category"}
# Campos Studio conocidos de Soles (se proponen por defecto si existen)
KNOWN_SOURCES = {"brand": ["x_studio_marca"], "product_type": ["x_studio_many2one_field_9no_1k2oe7g64"]}


class SolesFieldMigrationWizard(models.TransientModel):
    """Copia los valores de un campo existente (p. ej. de Studio) al campo del módulo.

    Acepta campos de texto, selección o relación (many2one). Crea los valores del
    catálogo que no existan (marcas, tipos, categorías) y los asigna a cada producto.
    A partir de ahí el módulo usa su propio campo para toda la funcionalidad.
    """

    _name = "soles.field.migration.wizard"
    _description = "Migrar datos de un campo existente"

    target = fields.Selection(TARGETS, string="Llenar el campo", required=True, default="brand")
    source_field_id = fields.Many2one(
        "ir.model.fields", string="Tomar los datos de", required=True, ondelete="cascade",
        domain="[('model', 'in', ('product.template', 'product.product')),"
               " ('ttype', 'in', ('char', 'selection', 'many2one')),"
               " ('name', 'not in', ('soles_brand_id', 'soles_product_type_id', 'categ_id'))]")
    source_type = fields.Selection(related="source_field_id.ttype", string="Tipo de campo")
    category_parent_id = fields.Many2one(
        "product.category", string="Crear categorías nuevas dentro de",
        help="Solo para destino Categoría: dónde crear las categorías que no existan.")
    create_missing = fields.Boolean("Crear valores que no existan", default=True)
    overwrite = fields.Boolean("Sobrescribir productos que ya tienen valor", default=False)
    include_archived = fields.Boolean("Incluir productos archivados", default=True)
    preview = fields.Html(compute="_compute_preview")
    result = fields.Html(readonly=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        target = res.get("target", "brand")
        res.setdefault("source_field_id", self._soles_known_source(target).id)
        return res

    @api.model
    def _soles_known_source(self, target):
        names = KNOWN_SOURCES.get(target, [])
        return self.env["ir.model.fields"].search(
            [("model", "in", ("product.template", "product.product")), ("name", "in", names)], limit=1)

    @api.onchange("target")
    def _onchange_target(self):
        known = self._soles_known_source(self.target)
        if known:
            self.source_field_id = known

    # ------------------------------------------------------------------
    def _soles_records(self):
        Model = self.env[self.source_field_id.model].sudo()
        if self.include_archived:
            Model = Model.with_context(active_test=False)
        return Model.search([(self.source_field_id.name, "!=", False)])

    def _soles_value(self, record):
        """Texto del valor de origen para el registro."""
        field = record._fields[self.source_field_id.name]
        value = record[self.source_field_id.name]
        if not value:
            return False
        if field.type == "many2one":
            return (value.display_name or "").strip()
        if field.type == "selection":
            return (dict(field._description_selection(self.env)).get(value) or value).strip()
        return str(value).strip()

    def _soles_template(self, record):
        return record if record._name == "product.template" else record.product_tmpl_id

    @api.depends("source_field_id", "target")
    def _compute_preview(self):
        for wiz in self:
            if not wiz.source_field_id:
                wiz.preview = False
                continue
            records = wiz._soles_records()
            values = {}
            for rec in records:
                val = wiz._soles_value(rec)
                if val:
                    values[val] = values.get(val, 0) + 1
            top = sorted(values.items(), key=lambda kv: -kv[1])[:15]
            rows = "".join(f"<tr><td>{v}</td><td class='text-end'>{n}</td></tr>" for v, n in top)
            wiz.preview = _(
                "<p><b>%(n)s</b> productos con valor en <code>%(f)s</code> · <b>%(d)s</b> valores distintos.</p>"
                "<table class='table table-sm'><thead><tr><th>Valor</th><th class='text-end'>Productos</th>"
                "</tr></thead><tbody>%(rows)s</tbody></table>",
                n=len(records), f=wiz.source_field_id.name, d=len(values), rows=rows)

    # ------------------------------------------------------------------
    def _soles_catalog_lookup(self, name):
        Target = self.env[TARGET_MODEL[self.target]].sudo().with_context(active_test=False)
        if self.target == "category":
            rec = Target.search([("complete_name", "=ilike", name)], limit=1) or \
                Target.search([("name", "=ilike", name)], limit=1)
            if not rec and self.create_missing:
                rec = Target.create({"name": name, "parent_id": self.category_parent_id.id or False})
            return rec, False
        rec = Target.search([("name", "=ilike", name)], limit=1)
        if not rec and self.create_missing:
            rec = Target.create({"name": name})
        return rec, False

    def action_migrate(self):
        self.ensure_one()
        target_field = TARGET_FIELD[self.target]
        cache, created = {}, 0
        updated = skipped = missing = 0
        Target = self.env[TARGET_MODEL[self.target]].sudo().with_context(active_test=False)
        before = Target.search_count([])
        for rec in self._soles_records():
            name = self._soles_value(rec)
            if not name:
                continue
            template = self._soles_template(rec).sudo()
            if template[target_field] and not self.overwrite:
                skipped += 1
                continue
            key = name.lower()
            if key not in cache:
                cache[key] = self._soles_catalog_lookup(name)[0]
            value = cache[key]
            if not value:
                missing += 1
                continue
            if template[target_field] != value:
                template.write({target_field: value.id})
                updated += 1
        created = Target.search_count([]) - before
        label = dict(TARGETS)[self.target]
        self.result = _(
            "<p>Migración a <b>%(label)s</b> desde <code>%(src)s</code> terminada:</p><ul>"
            "<li>%(updated)s productos actualizados</li><li>%(created)s valores nuevos creados</li>"
            "<li>%(skipped)s productos ya tenían valor (sin cambios)</li>"
            "<li>%(missing)s sin valor equivalente (activa 'Crear valores que no existan')</li></ul>",
            label=label, src=self.source_field_id.name, updated=updated, created=created,
            skipped=skipped, missing=missing)
        self.env["ir.config_parameter"].sudo().set_param(
            f"soles_pricing.migrated_{self.target}", f"{self.source_field_id.model}.{self.source_field_id.name}")
        return {
            "type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id,
            "view_mode": "form", "target": "new", "name": _("Migración terminada"),
        }

    # ------------------------------------------------------------------
    @api.model
    def api_migrate(self, target, source_field, create_missing=True, overwrite=False,
                    category_parent_id=False):
        """Migra por API. `source_field` = nombre técnico (ej. 'x_studio_marca')."""
        field = self.env["ir.model.fields"].search(
            [("model", "in", ("product.template", "product.product")), ("name", "=", source_field)], limit=1)
        if not field:
            raise UserError(_("No existe el campo %s en productos.", source_field))
        wiz = self.create({"target": target, "source_field_id": field.id, "create_missing": create_missing,
                           "overwrite": overwrite, "category_parent_id": category_parent_id})
        wiz.action_migrate()
        return wiz.result
