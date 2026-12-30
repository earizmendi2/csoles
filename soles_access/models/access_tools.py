"""Cálculo de permisos efectivos. No depende de la sesión del usuario evaluado."""
from lxml import etree

from odoo import api, models

# Grupos que Odoo o el propio usuario administran solos: la sincronización no los toca.
AUTOMATIC_GROUPS = [
    "base.group_multi_company",
    "mail.group_mail_notification_type_inbox",
    "hr_holidays.group_hr_holidays_responsible",
    "hr_attendance.group_hr_attendance_officer",
    "hr_recruitment.group_hr_recruitment_interviewer",
    "project_todo.group_onboarding_todo",
]
# Grupos que solo un administrador del sistema puede incluir en un rol.
CRITICAL_GROUPS = [
    "base.group_system",
    "base.group_erp_manager",
    "soles_access.group_access_manager",
]
# Registros en los que se compara el permiso contra el uso real.
USAGE_MODELS = [
    "sale.order", "crm.lead", "res.partner", "product.template", "product.supplierinfo",
    "product.pricelist.item", "account.move", "account.payment", "purchase.order",
    "stock.picking", "stock.scrap", "repair.order", "mrp.production", "hr.employee",
    "hr.contract", "hr.applicant", "sign.request", "approval.request", "helpdesk.ticket",
    "project.project", "project.task", "maintenance.equipment", "mail.template",
    "documents.document",
]
# Pantallas que se revisan para detectar lecturas faltantes.
FORM_MODELS = [
    "sale.order", "crm.lead", "res.partner", "product.template", "stock.picking",
    "purchase.order", "account.move",
]
PERMS = [("read", "ver"), ("create", "crear"), ("write", "editar"), ("unlink", "borrar")]


class SolesAccessTools(models.AbstractModel):
    _name = "soles.access.tools"
    _description = "Herramientas de cálculo de accesos"

    @api.model
    def _automatic_groups(self):
        groups = self.env["res.groups"].sudo()
        for xmlid in AUTOMATIC_GROUPS:
            groups |= self.env.ref(xmlid, raise_if_not_found=False) or groups.browse()
        return groups

    @api.model
    def _critical_groups(self):
        groups = self.env["res.groups"].sudo()
        for xmlid in CRITICAL_GROUPS:
            groups |= self.env.ref(xmlid, raise_if_not_found=False) or groups.browse()
        return groups

    @api.model
    def _closure(self, groups):
        groups = groups.sudo()
        return groups | groups.trans_implied_ids

    @api.model
    def _access_map(self, groups):
        """{modelo: {'read', 'create', ...}} para un conjunto de grupos."""
        self.env["ir.model.access"].flush_model()
        self.env.cr.execute(
            """
            SELECT m.model, bool_or(a.perm_read), bool_or(a.perm_create),
                   bool_or(a.perm_write), bool_or(a.perm_unlink)
              FROM ir_model_access a
              JOIN ir_model m ON m.id = a.model_id
             WHERE a.active AND NOT m.transient
               AND (a.group_id IS NULL OR a.group_id = ANY(%s))
             GROUP BY m.model
            """,
            [groups.ids],
        )
        return {
            row[0]: {perm for (perm, _label), ok in zip(PERMS, row[1:]) if ok}
            for row in self.env.cr.fetchall()
        }

    @api.model
    def _groups_expression_ok(self, expression, groups):
        """Evalúa el atributo groups="a.b,!c.d" de una vista."""
        positive, negative = [], []
        for token in (expression or "").split(","):
            token = token.strip()
            if token:
                (negative if token.startswith("!") else positive).append(token.lstrip("!"))

        def has(xmlid):
            group = self.env.ref(xmlid, raise_if_not_found=False)
            return bool(group) and group.id in groups.ids

        if any(has(x) for x in negative):
            return False
        return not positive or any(has(x) for x in positive)

    @api.model
    def _missing_reads(self, groups, access=None):
        """Listas dentro de un formulario visible que el usuario no podría leer.

        Es la causa típica de "No puede acceder a los registros ..." al abrir una
        pantalla que sí debería poder ver.
        """
        access = access if access is not None else self._access_map(groups)
        View = self.env["ir.ui.view"].sudo()
        missing = {}
        for model_name in FORM_MODELS:
            if model_name not in self.env or "read" not in access.get(model_name, ()):
                continue
            view_id = View.default_view(model_name, "form")
            if not view_id:
                continue
            arch = etree.fromstring(View.browse(view_id).get_combined_arch())
            fields_ = self.env[model_name]._fields
            for node in arch.iter("field"):
                if any(parent.tag == "field" for parent in node.iterancestors()):
                    continue
                field = fields_.get(node.get("name"))
                if not field or field.type not in ("many2many", "one2many"):
                    continue
                expressions = [node.get("groups"), field.groups]
                expressions += [parent.get("groups") for parent in node.iterancestors()]
                if not all(self._groups_expression_ok(e, groups) for e in expressions):
                    continue
                comodel = field.comodel_name
                if self.env[comodel]._transient or "read" in access.get(comodel, ()):
                    continue
                missing.setdefault(comodel, set()).add(model_name)
        return missing

    @api.model
    def _usage(self, user, model_name, days):
        """Cuántos registros creó el usuario en los últimos días."""
        if model_name not in self.env or not self.env[model_name]._auto:
            return 0
        model = self.env[model_name].sudo().with_context(active_test=False)
        self.env.cr.execute("SELECT (now() at time zone 'UTC') - %s * interval '1 day'", [days])
        since = self.env.cr.fetchone()[0]
        return model.search_count([("create_uid", "=", user.id), ("create_date", ">=", since)])

    @api.model
    def _model_label(self, model_name):
        return self.env["ir.model"]._get(model_name).sudo().name or model_name
