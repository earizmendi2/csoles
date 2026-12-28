import logging
import time

from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)

TARGETS = [
    ("companies", "Empresas"),
    ("contacts", "Contactos (personas)"),
    ("both", "Empresas y contactos"),
]
BATCH = 500
FAST_CTX = {"tracking_disable": True, "mail_notrack": True, "mail_create_nolog": True,
            "active_test": False, "soles_skip_initial_level": True}


class SolesLevelAssignmentJob(models.Model):
    """Asignación masiva de nivel inicial, en segundo plano y por lotes."""

    _name = "soles.level.assignment.job"
    _description = "Asignación masiva de nivel"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char(compute="_compute_name", store=True)
    level_id = fields.Many2one("soles.customer.level", string="Nivel", required=True, ondelete="restrict")
    target = fields.Selection(TARGETS, string="Aplicar a", required=True, default="companies")
    only_without_level = fields.Boolean("Solo clientes sin nivel", default=True)
    apply_web = fields.Boolean("Aplicar el nivel también en eCommerce", default=True)
    approve_ecommerce = fields.Boolean("Marcar como partner aprobado (comprar en la tienda)", default=False)
    state = fields.Selection([("queued", "En cola"), ("running", "En proceso"), ("done", "Terminada"),
                              ("failed", "Con error")], default="queued", required=True, tracking=True)
    user_id = fields.Many2one("res.users", string="Solicitó", default=lambda self: self.env.user)
    last_id = fields.Integer()
    total = fields.Integer("Total")
    updated = fields.Integer("Clientes actualizados")
    progress = fields.Float("Avance %", compute="_compute_progress")
    error = fields.Text("Error")
    date_start = fields.Datetime("Inicio")
    date_end = fields.Datetime("Fin")

    @api.depends("level_id", "target")
    def _compute_name(self):
        for job in self:
            job.name = f"{job.level_id.name or ''} → {dict(TARGETS).get(job.target, '')}"

    def _compute_progress(self):
        for job in self:
            job.progress = (job.updated / job.total * 100.0) if job.total else (100.0 if job.state == "done" else 0)

    def _domain(self):
        self.ensure_one()
        return self.env["res.partner"]._soles_initial_level_domain(self.target, self.only_without_level)

    def _run_batch(self):
        self.ensure_one()
        Partner = self.env["res.partner"].sudo().with_context(**FAST_CTX)
        domain = self._domain()
        if not self.total:
            self.total = Partner.search_count(domain)
        partners = Partner.search(domain + [("id", ">", self.last_id)], order="id", limit=BATCH)
        if not partners:
            return False
        vals = {"soles_default_level_id": self.level_id.id, "soles_web_level_enabled": self.apply_web}
        if self.approve_ecommerce:
            vals["soles_approved_partner"] = True
        partners.write(vals)
        self.updated += len(partners)
        self.last_id = partners[-1].id
        return len(partners) == BATCH

    def run_now(self, commit=False, max_seconds=None):
        started = time.time()
        for job in self:
            if job.state == "done":
                continue
            job.write({"state": "running", "date_start": job.date_start or fields.Datetime.now(), "error": False})
            try:
                while job._run_batch():
                    if commit:
                        self.env.cr.commit()
                    if max_seconds and time.time() - started > max_seconds:
                        return False
                if job.only_without_level:
                    # Los contactos que heredan el nivel de su empresa también cuentan como asignados
                    remaining = self.env["res.partner"].sudo().with_context(active_test=False).search_count(job._domain())
                    job.updated = job.total - remaining
                job.write({"state": "done", "date_end": fields.Datetime.now()})
                job.message_post(body=_("Nivel %(l)s asignado a %(n)s clientes.", l=job.level_id.name, n=job.updated),
                                 partner_ids=job.user_id.partner_id.ids, subtype_xmlid="mail.mt_comment")
                if commit:
                    self.env.cr.commit()
            except Exception as exc:  # noqa: BLE001
                _logger.exception("Error en asignación de nivel %s", job.id)
                if commit:
                    self.env.cr.rollback()
                job.write({"state": "failed", "error": str(exc)})
                if commit:
                    self.env.cr.commit()
        return True

    @api.model
    def _cron_process(self):
        self.search([("state", "in", ("queued", "running"))], order="id").run_now(commit=True, max_seconds=240)
        if self.search_count([("state", "in", ("queued", "running"))]):
            self.env.ref("soles_pricing.ir_cron_soles_level_assignment")._trigger()

    def action_retry(self):
        self.write({"state": "queued", "error": False})
        self.env.ref("soles_pricing.ir_cron_soles_level_assignment")._trigger()
        return True


class SolesInitialLevelWizard(models.TransientModel):
    _name = "soles.initial.level.wizard"
    _description = "Asignar nivel inicial a clientes"

    level_id = fields.Many2one("soles.customer.level", string="Nivel a asignar", required=True)
    target = fields.Selection(TARGETS, string="Aplicar a", required=True, default="companies")
    only_without_level = fields.Boolean("Solo clientes que aún no tienen nivel", default=True)
    apply_web = fields.Boolean("Aplicar el nivel también en eCommerce", default=True)
    approve_ecommerce = fields.Boolean("Marcar como partner aprobado para comprar en la tienda", default=False)
    count = fields.Integer("Clientes que se actualizarán", compute="_compute_count")

    @api.depends("target", "only_without_level")
    def _compute_count(self):
        Partner = self.env["res.partner"].sudo().with_context(active_test=False)
        for wiz in self:
            wiz.count = Partner.search_count(Partner._soles_initial_level_domain(wiz.target, wiz.only_without_level))

    def action_assign(self):
        self.ensure_one()
        job = self.env["soles.level.assignment.job"].sudo().create({
            "level_id": self.level_id.id, "target": self.target, "only_without_level": self.only_without_level,
            "apply_web": self.apply_web, "approve_ecommerce": self.approve_ecommerce,
            "user_id": self.env.user.id})
        self.env.ref("soles_pricing.ir_cron_soles_level_assignment")._trigger()
        return {"type": "ir.actions.act_window", "res_model": "soles.level.assignment.job", "res_id": job.id,
                "view_mode": "form", "target": "current", "name": _("Asignación en proceso")}
