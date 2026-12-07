import logging
import time

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

TARGETS = [
    ("brand", "Marca (Control de Precios)"),
    ("product_type", "Tipo de producto (Control de Precios)"),
    ("category", "Categoría de producto (nativa de Odoo)"),
]
TARGET_FIELD = {"brand": "soles_brand_id", "product_type": "soles_product_type_id", "category": "categ_id"}
TARGET_MODEL = {"brand": "soles.brand", "product_type": "soles.product.type", "category": "product.category"}
# Campos Studio conocidos de Soles (se proponen por defecto si existen)
KNOWN_SOURCES = {"brand": ["x_studio_marca"], "product_type": ["x_studio_many2one_field_9no_1k2oe7g64"]}
SOURCE_MODELS = ("product.template", "product.product")
SOURCE_TYPES = ("char", "selection", "many2one")
EXCLUDED = ("soles_brand_id", "soles_product_type_id", "categ_id")
BATCH_SIZE = 500
# Contexto para escrituras masivas: sin historial ni notificaciones
FAST_CTX = {"tracking_disable": True, "mail_notrack": True, "mail_create_nolog": True,
            "mail_create_nosubscribe": True, "active_test": False}


def _source_selection(env):
    """Campos candidatos (con sudo: los usuarios normales no pueden leer ir.model.fields)."""
    flds = env["ir.model.fields"].sudo().search([
        ("model", "in", SOURCE_MODELS), ("ttype", "in", SOURCE_TYPES),
        ("name", "not in", EXCLUDED), ("store", "=", True),
    ], order="model, field_description")
    res = []
    for f in flds:
        model_label = _("Producto") if f.model == "product.template" else _("Variante")
        res.append((f"{f.model}:{f.name}", f"{f.field_description} ({f.name}) · {f.ttype} · {model_label}"))
    return res


class SolesFieldMigrationJob(models.Model):
    """Migración en segundo plano, por lotes, para catálogos grandes (Odoo.sh corta
    las operaciones largas y deshace todo si se hacen de una sola vez)."""

    _name = "soles.field.migration.job"
    _description = "Migración de campo existente"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char(compute="_compute_name", store=True)
    target = fields.Selection(TARGETS, string="Campo destino", required=True)
    source = fields.Char("Campo origen", required=True, help="modelo:campo, ej. product.template:x_studio_marca")
    create_missing = fields.Boolean("Crear valores que no existan", default=True)
    overwrite = fields.Boolean("Sobrescribir productos con valor", default=False)
    include_archived = fields.Boolean("Incluir productos archivados", default=True)
    category_parent_id = fields.Many2one("product.category", string="Crear categorías dentro de")
    state = fields.Selection([
        ("queued", "En cola"), ("running", "En proceso"), ("done", "Terminada"), ("failed", "Con error"),
    ], default="queued", required=True, tracking=True)
    user_id = fields.Many2one("res.users", string="Solicitó", default=lambda self: self.env.user)
    last_id = fields.Integer("Último registro procesado")
    total = fields.Integer("Total a revisar")
    processed = fields.Integer("Revisados")
    updated = fields.Integer("Productos actualizados")
    created = fields.Integer("Valores creados")
    skipped = fields.Integer("Ya tenían valor")
    missing = fields.Integer("Sin equivalente")
    progress = fields.Float("Avance %", compute="_compute_progress")
    error = fields.Text("Error")
    date_start = fields.Datetime("Inicio")
    date_end = fields.Datetime("Fin")

    @api.depends("target", "source")
    def _compute_name(self):
        for job in self:
            job.name = f"{dict(TARGETS).get(job.target, '')} ← {job.source or ''}"

    def _compute_progress(self):
        for job in self:
            job.progress = (job.processed / job.total * 100.0) if job.total else (100.0 if job.state == "done" else 0)

    # ------------------------------------------------------------------
    def _source_parts(self):
        self.ensure_one()
        model, field = self.source.split(":", 1)
        if model not in SOURCE_MODELS or field not in self.env[model]._fields:
            raise UserError(_("El campo %s no existe.", self.source))
        ftype = self.env[model]._fields[field].type
        if ftype not in SOURCE_TYPES:
            raise UserError(_("El campo %(f)s es de tipo %(t)s; solo se aceptan texto, selección o relación.",
                              f=self.source, t=ftype))
        return model, field

    def _source_domain(self, field):
        return [(field, "!=", False)]

    def _label(self, record, field):
        fdef = record._fields[field]
        value = record[field]
        if not value:
            return False
        if fdef.type == "many2one":
            return (value.display_name or "").strip()
        if fdef.type == "selection":
            return (dict(fdef._description_selection(self.env)).get(value) or value).strip()
        return str(value).strip()

    @api.model
    def _label_value(self, fdef, value):
        """Texto de un valor ya leído (para la vista previa con _read_group)."""
        if not value:
            return ""
        if fdef.type == "many2one":
            return value.sudo().display_name or ""
        if fdef.type == "selection":
            return dict(fdef._description_selection(self.env)).get(value) or value
        return str(value)

    def _catalog_cache(self):
        """{nombre_en_minúsculas: id} del catálogo destino (comparación exacta, sin comodines)."""
        Target = self.env[TARGET_MODEL[self.target]].sudo().with_context(active_test=False)
        cache = {}
        for rec in Target.search_read([], ["name", "complete_name"] if self.target == "category" else ["name"]):
            cache.setdefault((rec["name"] or "").strip().lower(), rec["id"])
            if self.target == "category" and rec.get("complete_name"):
                cache.setdefault(rec["complete_name"].strip().lower(), rec["id"])
        return cache

    def _run_batch(self):
        """Procesa un lote. Devuelve True si quedan registros pendientes."""
        self.ensure_one()
        model, field = self._source_parts()
        Source = self.env[model].sudo().with_context(**FAST_CTX)
        if not self.include_archived:
            Source = Source.with_context(active_test=True)
        domain = self._source_domain(field)
        if not self.total:
            self.total = Source.search_count(domain)
        records = Source.search(domain + [("id", ">", self.last_id)], order="id", limit=BATCH_SIZE)
        if not records:
            return False
        target_field = TARGET_FIELD[self.target]
        Target = self.env[TARGET_MODEL[self.target]].sudo().with_context(**FAST_CTX)
        cache = self._catalog_cache()
        groups = {}   # id destino -> set(template ids)
        for rec in records:
            name = self._label(rec, field)
            if not name:
                continue
            template = rec if model == "product.template" else rec.product_tmpl_id
            if template[target_field] and not self.overwrite:
                self.skipped += 1
                continue
            key = name.lower()
            target_id = cache.get(key)
            if not target_id and self.create_missing:
                vals = {"name": name}
                if self.target == "category":
                    vals["parent_id"] = self.category_parent_id.id or False
                target_id = Target.create(vals).id
                cache[key] = target_id
                self.created += 1
            if not target_id:
                self.missing += 1
                continue
            if template[target_field].id != target_id:
                groups.setdefault(target_id, set()).add(template.id)
        Template = self.env["product.template"].sudo().with_context(**FAST_CTX)
        for target_id, tmpl_ids in groups.items():
            Template.browse(list(tmpl_ids)).write({target_field: target_id})
            self.updated += len(tmpl_ids)
        self.processed += len(records)
        self.last_id = records[-1].id
        return len(records) == BATCH_SIZE

    def _finish(self):
        self.ensure_one()
        self.write({"state": "done", "date_end": fields.Datetime.now()})
        self.env["ir.config_parameter"].sudo().set_param(f"soles_pricing.migrated_{self.target}", self.source)
        body = _("Migración terminada: %(u)s productos actualizados, %(c)s valores creados, "
                 "%(s)s ya tenían valor, %(m)s sin equivalente.",
                 u=self.updated, c=self.created, s=self.skipped, m=self.missing)
        self.message_post(body=body, partner_ids=self.user_id.partner_id.ids, subtype_xmlid="mail.mt_comment")

    def run_now(self, commit=False, max_seconds=None):
        """Ejecuta (o continúa) la migración. Con `commit` guarda cada lote (uso en tarea programada)."""
        started = time.time()
        for job in self:
            if job.state in ("done",):
                continue
            job.write({"state": "running", "date_start": job.date_start or fields.Datetime.now(), "error": False})
            try:
                while job._run_batch():
                    if commit:
                        self.env.cr.commit()
                    if max_seconds and time.time() - started > max_seconds:
                        return False   # continúa en la siguiente ejecución
                job._finish()
                if commit:
                    self.env.cr.commit()
            except Exception as exc:  # noqa: BLE001
                _logger.exception("Error en migración %s", job.id)
                if commit:
                    self.env.cr.rollback()
                job.write({"state": "failed", "error": str(exc)})
                job.message_post(body=_("La migración falló: %s", exc), partner_ids=job.user_id.partner_id.ids)
                if commit:
                    self.env.cr.commit()
        return True

    @api.model
    def _cron_process(self):
        jobs = self.search([("state", "in", ("queued", "running"))], order="id")
        jobs.run_now(commit=True, max_seconds=240)
        if self.search_count([("state", "in", ("queued", "running"))]):
            self.env.ref("soles_pricing.ir_cron_soles_field_migration")._trigger()

    def action_retry(self):
        self.write({"state": "queued", "error": False})
        self.env.ref("soles_pricing.ir_cron_soles_field_migration")._trigger()
        return True


class SolesFieldMigrationWizard(models.TransientModel):
    """Copia los valores de un campo existente (p. ej. de Studio) al campo del módulo.

    Acepta campos de texto, selección o relación (many2one). Crea los valores del
    catálogo que no existan (marcas, tipos, categorías) y los asigna a cada producto.
    Se ejecuta en segundo plano por lotes y avisa al terminar.
    """

    _name = "soles.field.migration.wizard"
    _description = "Migrar datos de un campo existente"

    target = fields.Selection(TARGETS, string="Llenar el campo", required=True, default="brand")
    source = fields.Selection(selection=lambda self: _source_selection(self.env), string="Tomar los datos de",
                              required=True)
    source_type = fields.Char("Tipo de campo", compute="_compute_preview")
    category_parent_id = fields.Many2one(
        "product.category", string="Crear categorías nuevas dentro de",
        help="Solo para destino Categoría: dónde crear las categorías que no existan.")
    create_missing = fields.Boolean("Crear valores que no existan", default=True)
    overwrite = fields.Boolean("Sobrescribir productos que ya tienen valor", default=False)
    include_archived = fields.Boolean("Incluir productos archivados", default=True)
    preview = fields.Html(compute="_compute_preview", sanitize=False)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        res.setdefault("source", self._soles_known_source(res.get("target", "brand")))
        return res

    @api.model
    def _soles_known_source(self, target):
        keys = dict(_source_selection(self.env))
        for model in SOURCE_MODELS:
            for name in KNOWN_SOURCES.get(target, []):
                if f"{model}:{name}" in keys:
                    return f"{model}:{name}"
        return False

    @api.onchange("target")
    def _onchange_target(self):
        known = self._soles_known_source(self.target)
        if known:
            self.source = known

    @api.depends("source", "target", "include_archived")
    def _compute_preview(self):
        for wiz in self:
            wiz.preview = False
            wiz.source_type = False
            if not wiz.source:
                continue
            model, field = wiz.source.split(":", 1)
            Model = self.env[model].sudo().with_context(active_test=not wiz.include_archived)
            fdef = Model._fields.get(field)
            if not fdef:
                continue
            wiz.source_type = fdef.type
            groups = Model._read_group([(field, "!=", False)], [field], ["__count"], order="__count desc")
            job = self.env["soles.field.migration.job"]
            total = sum(c for _v, c in groups)
            rows = Markup("").join(
                Markup("<tr><td>%s</td><td class='text-end'>%s</td></tr>") % (
                    job._label_value(fdef, value), count) for value, count in groups[:15])
            wiz.preview = Markup(
                "<p><b>%s</b> %s <code>%s</code> · <b>%s</b> %s</p>"
                "<table class='table table-sm'><thead><tr><th>%s</th><th class='text-end'>%s</th></tr></thead>"
                "<tbody>%s</tbody></table>") % (
                total, _("productos con valor en"), field, len(groups), _("valores distintos"),
                _("Valor"), _("Productos"), rows)

    def action_migrate(self):
        self.ensure_one()
        job = self.env["soles.field.migration.job"].sudo().create({
            "target": self.target, "source": self.source, "create_missing": self.create_missing,
            "overwrite": self.overwrite, "include_archived": self.include_archived,
            "category_parent_id": self.category_parent_id.id, "user_id": self.env.user.id,
        })
        job._source_parts()   # valida antes de encolar
        self.env.ref("soles_pricing.ir_cron_soles_field_migration")._trigger()
        return {
            "type": "ir.actions.act_window", "res_model": "soles.field.migration.job", "res_id": job.id,
            "view_mode": "form", "target": "current", "name": _("Migración en proceso"),
        }

    # ------------------------------------------------------------------
    @api.model
    def api_migrate(self, target, source_field, create_missing=True, overwrite=False,
                    category_parent_id=False, run_now=False):
        """Migra por API. `source_field` = nombre técnico (ej. 'x_studio_marca') o 'modelo:campo'.

        Por defecto deja la migración en cola (segundo plano) y devuelve el id del trabajo.
        Con run_now=True la ejecuta en la misma llamada (solo para catálogos chicos).
        """
        if ":" not in source_field:
            keys = dict(_source_selection(self.env))
            source_field = next((f"{m}:{source_field}" for m in SOURCE_MODELS
                                 if f"{m}:{source_field}" in keys), source_field)
        job = self.env["soles.field.migration.job"].sudo().create({
            "target": target, "source": source_field, "create_missing": create_missing,
            "overwrite": overwrite, "category_parent_id": category_parent_id})
        job._source_parts()
        if run_now:
            job.run_now()
        else:
            self.env.ref("soles_pricing.ir_cron_soles_field_migration")._trigger()
        return {"job_id": job.id, "state": job.state, "updated": job.updated, "created": job.created,
                "skipped": job.skipped, "missing": job.missing}
