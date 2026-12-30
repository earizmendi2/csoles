from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.access_tools import PERMS, USAGE_MODELS
from ..models.screen import CAPABILITIES


def _html_list(items):
    if not items:
        return False
    return Markup("<ul class='mb-0'>%s</ul>") % Markup("").join(
        Markup("<li>%s</li>") % escape(i) for i in items)


class SolesAccessPreview(models.TransientModel):
    _name = "soles.access.preview"
    _description = "Simulación de accesos"

    name = fields.Char(default="Simulación de accesos", readonly=True)
    line_ids = fields.One2many("soles.access.preview.line", "preview_id", "Usuarios")
    ready_count = fields.Integer("Por aplicar", compute="_compute_counts")
    warning_count = fields.Integer("Con avisos", compute="_compute_counts")

    @api.depends("line_ids.selected", "line_ids.role_id", "line_ids.has_warning")
    def _compute_counts(self):
        for rec in self:
            rec.ready_count = len(rec.line_ids.filtered(lambda l: l.selected and l.role_id))
            rec.warning_count = len(rec.line_ids.filtered("has_warning"))

    @api.model
    def _open(self, users):
        users = users.filtered(lambda u: not u.share and u.id != api.SUPERUSER_ID)
        if not users:
            raise UserError(_("No hay usuarios internos para simular."))
        lines = []
        for user in users.sudo():
            current = user.soles_assignment_ids.filtered(lambda a: a.origin == "job").role_id[:1]
            role = user.soles_suggested_role_id or current
            lines.append((0, 0, {"user_id": user.id, "role_id": role.id, "selected": False}))
        preview = self.create({"line_ids": lines})
        return {
            "type": "ir.actions.act_window", "name": _("Simulación de accesos"),
            "res_model": self._name, "res_id": preview.id, "view_mode": "form",
            "target": "current",
        }

    @api.model
    def action_open_all(self):
        """Todos los usuarios internos que aún no tienen rol y cuyo puesto sí lo tiene."""
        self.env["res.users"]._soles_require_manager()
        users = self.env["res.users"].sudo().search(
            [("share", "=", False), ("soles_managed", "=", False), ("id", "!=", api.SUPERUSER_ID)])
        return self._open(users.filtered("soles_suggested_role_id").with_user(self.env.user))

    def action_select_all(self):
        self.line_ids.filtered("role_id").selected = True
        return True

    def action_apply(self):
        self.ensure_one()
        self.env["res.users"]._soles_require_manager()
        lines = self.line_ids.filtered(lambda l: l.selected and l.role_id)
        if not lines:
            raise UserError(_("Marca al menos un usuario con rol."))
        for line in lines:
            line.user_id._soles_apply(line.role_id)
        return self.env["ir.actions.act_window"]._for_xml_id("soles_access.action_access_users")


class SolesAccessPreviewLine(models.TransientModel):
    _name = "soles.access.preview.line"
    _description = "Simulación de un usuario"

    preview_id = fields.Many2one("soles.access.preview", required=True, ondelete="cascade")
    selected = fields.Boolean("Aplicar")
    user_id = fields.Many2one("res.users", "Usuario", required=True, readonly=True)
    job = fields.Char("Puesto", related="user_id.soles_job")
    role_id = fields.Many2one(
        "soles.access.role", "Rol", domain=[("is_extra", "=", False)])
    extra_names = fields.Char("Complementos", compute="_compute_result")
    gained_count = fields.Integer("Gana", compute="_compute_result")
    lost_count = fields.Integer("Pierde", compute="_compute_result")
    has_warning = fields.Boolean("Aviso", compute="_compute_result")
    warning_html = fields.Html("Revisar antes de aplicar", compute="_compute_result")
    gained_html = fields.Html("Permisos que gana", compute="_compute_result")
    lost_html = fields.Html("Permisos que pierde", compute="_compute_result")
    access_html = fields.Html("Qué cambia en cada registro", compute="_compute_result")
    operations_html = fields.Html("Acciones críticas que podrá hacer", compute="_compute_result")
    screen_html = fields.Html("Qué no verá en pantalla", compute="_compute_result")

    @api.depends("user_id", "role_id")
    def _compute_result(self):
        tools_ = self.env["soles.access.tools"]
        days = int(self.env["ir.config_parameter"].sudo().get_param(
            "soles_access.usage_days", "180"))
        maps, reads = {}, {}

        def access(groups):
            key = tuple(sorted(groups.ids))
            if key not in maps:
                maps[key] = tools_._access_map(groups)
            return maps[key]

        def missing(groups):
            key = tuple(sorted(groups.ids))
            if key not in reads:
                reads[key] = tools_._missing_reads(groups, access(groups))
            return reads[key]

        for line in self:
            user = line.user_id.sudo()
            extras = user.soles_assignment_ids.filtered(
                lambda a: a.origin == "manual" and a.is_enabled).role_id
            line.extra_names = ", ".join(extras.mapped("name")) or False
            if not line.role_id:
                line.update({
                    "gained_count": 0, "lost_count": 0, "has_warning": True,
                    "warning_html": _html_list([_("Su puesto no tiene rol. Elige uno.")]),
                    "gained_html": False, "lost_html": False, "access_html": False,
                    "operations_html": False, "screen_html": False,
                })
                continue
            roles = line.role_id.sudo() | extras
            current, expected = user.groups_id, user._soles_expected_groups(roles)
            before, after = access(current), access(expected)
            warnings, changes = [], []
            for name in USAGE_MODELS:
                if name not in self.env:
                    continue
                old, new = before.get(name, set()), after.get(name, set())
                lost = [label for perm, label in PERMS if perm in old - new]
                won = [label for perm, label in PERMS if perm in new - old]
                label = tools_._model_label(name)
                if lost:
                    changes.append(_("%(m)s: deja de %(p)s", m=label, p=", ".join(lost)))
                if won:
                    changes.append(_("%(m)s: podrá %(p)s", m=label, p=", ".join(won)))
                if "create" in old - new:
                    used = tools_._usage(user, name, days)
                    if used:
                        warnings.append(_(
                            "Creó %(n)s registros de %(m)s en %(d)s días y ya no podrá crearlos.",
                            n=used, m=label, d=days))
            already = missing(current)
            for comodel, screens in missing(expected).items():
                if comodel not in already:
                    warnings.append(_(
                        "Al abrir %(s)s puede salir error: no podrá leer %(m)s.",
                        s=", ".join(tools_._model_label(s) for s in sorted(screens)),
                        m=tools_._model_label(comodel)))
            for conflict in self.env["soles.access.conflict"]._find(roles.operation_ids):
                warnings.append(_("Funciones incompatibles: %s", conflict.name))
            critical = tools_._critical_groups()
            if current & critical and not expected & critical:
                warnings.append(_("Hoy es administrador del sistema o de accesos y dejará de serlo."))
            profile = self.env["soles.access.screen"]._profile_from_roles(roles)
            labels = dict(CAPABILITIES)
            screens = [_("En todas las pantallas: sin %s", labels[cap].lower())
                       for cap, allowed in profile["general"].items() if not allowed]
            for screen in line.role_id.sudo().screen_ids.filtered("summary"):
                screens.append(f"{screen.model_id.name}: {screen.summary}")
            line.update({
                "screen_html": _html_list(screens),
                "gained_count": len(expected - current), "lost_count": len(current - expected),
                "has_warning": bool(warnings), "warning_html": _html_list(warnings),
                "gained_html": _html_list((expected - current).mapped("full_name")),
                "lost_html": _html_list((current - expected).mapped("full_name")),
                "access_html": _html_list(changes),
                "operations_html": _html_list(roles.operation_ids.mapped("name")),
            })
