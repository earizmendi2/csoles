"""Revisión de los grupos de Odoo: qué dan, quién los tiene, dónde se usan y limpiarlos."""
import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.modules.module import get_module_path

from .access_tools import OPERATIONS

# Punto de partida de «los maneja Odoo solo». Después se edita en cada grupo.
AUTOMATIC_SEED = [
    "base.group_multi_company", "mail.group_mail_notification_type_inbox",
    "hr_holidays.group_hr_holidays_responsible", "hr_attendance.group_hr_attendance_officer",
    "hr_recruitment.group_hr_recruitment_interviewer", "project_todo.group_onboarding_todo",
]
EVERYTHING = ("", "[]", "[(1,'=',1)]", '[(1,"=",1)]')


class ResGroups(models.Model):
    _inherit = "res.groups"

    soles_automatic = fields.Boolean(
        "Lo maneja Odoo solo",
        help="Accesos Soles no lo quita ni lo agrega: Odoo lo pone según las preferencias del "
             "usuario o su función (por ejemplo, responsable de ausencias).")
    soles_archived = fields.Boolean("Archivado", readonly=True, copy=False)
    soles_custom = fields.Boolean(
        "Personalizado", compute="_compute_soles_custom", search="_search_soles_custom")
    soles_technical = fields.Boolean(compute="_compute_soles_technical", search="_search_soles_technical")
    soles_origin = fields.Char("Origen", compute="_compute_soles_custom")
    soles_user_count = fields.Integer("Usuarios", compute="_compute_soles_counts")
    soles_access_count = fields.Integer("Accesos", compute="_compute_soles_counts")
    soles_rule_count = fields.Integer("Reglas", compute="_compute_soles_counts")
    soles_all_access_ids = fields.One2many(
        "ir.model.access", "group_id", "Qué permite", context={"active_test": False})
    soles_role_ids = fields.Many2many(
        "soles.access.role", string="Roles que lo usan", compute="_compute_soles_usage")
    soles_usage = fields.Text("Dónde se usa", compute="_compute_soles_usage")
    soles_overridden = fields.Text("Quién lo anula", compute="_compute_soles_overridden")

    # ------------------------------------------------------------------ origen
    @api.model
    def _soles_origins(self):
        """{grupo: módulo instalado que lo trae}. Los demás se hicieron a mano o con Studio."""
        self.env.cr.execute("SELECT res_id, module FROM ir_model_data WHERE model = 'res.groups'")
        paths, result = {}, {}
        for group_id, module in self.env.cr.fetchall():
            if module not in paths:
                paths[module] = bool(get_module_path(module, display_warning=False))
            if paths[module]:
                result[group_id] = module
        return result

    def _compute_soles_custom(self):
        origins, technical = self._soles_origins(), self._soles_technical_ids()
        for group in self:
            group.soles_origin = origins.get(group.id) or (
                "Accesos Soles" if group.id in technical else _("Hecho a mano"))
            group.soles_custom = group.id not in origins and group.id not in technical

    @api.model
    def _search_soles_custom(self, operator, value):
        ids = list(set(self._soles_origins()) | self._soles_technical_ids())
        return [("id", "not in" if (operator == "=") == bool(value) else "in", ids)]

    @api.model
    def _soles_technical_ids(self):
        """Grupos propios de los roles y de las excepciones."""
        self.env["res.users"].flush_model(["soles_group_id"])
        self.env["soles.access.role"].flush_model(["group_id"])
        self.env.cr.execute("""
            SELECT group_id FROM soles_access_role WHERE group_id IS NOT NULL
            UNION SELECT soles_group_id FROM res_users WHERE soles_group_id IS NOT NULL""")
        return {row[0] for row in self.env.cr.fetchall()}

    def _compute_soles_technical(self):
        ids = self._soles_technical_ids()
        for group in self:
            group.soles_technical = group.id in ids

    @api.model
    def _search_soles_technical(self, operator, value):
        return [("id", "in" if (operator == "=") == bool(value) else "not in",
                 list(self._soles_technical_ids()))]

    @api.model
    def _soles_seed_automatic(self):
        for xmlid in AUTOMATIC_SEED:
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if group:
                group.sudo().soles_automatic = True

    # ------------------------------------------------------------------ análisis
    def _compute_soles_counts(self):
        for group in self.sudo():
            group.soles_user_count = len(group.users.filtered(lambda u: not u.share))
            group.soles_access_count = len(group.model_access)
            group.soles_rule_count = len(group.rule_groups)

    def _soles_references(self):
        """Lista de textos: pantallas, menús, automatizaciones y campos que lo mencionan."""
        self.ensure_one()
        group = self.sudo()
        View, Menu = self.env["ir.ui.view"].sudo(), self.env["ir.ui.menu"].sudo()
        views = View.search([("groups_id", "in", group.ids)])
        menus = Menu.with_context(**{"ir.ui.menu.full_list": True}).search([("groups_id", "in", group.ids)])
        actions = self.env["ir.actions.act_window"].sudo().search([("groups_id", "in", group.ids)])
        servers = self.env["ir.actions.server"].sudo().search([("groups_id", "in", group.ids)])
        used_fields = []
        for xmlid in filter(None, [group.get_external_id().get(group.id)]):
            word = re.compile(rf"(?<![\w.]){re.escape(xmlid)}(?![\w.])")
            views |= View.search([("arch_db", "ilike", xmlid)]).filtered(
                lambda v, word=word: word.search(v.arch_db or ""))
            servers |= self.env["ir.actions.server"].sudo().search([("code", "ilike", xmlid)]).filtered(
                lambda a, word=word: word.search(a.code or ""))
            for name, model in self.env.registry.items():
                used_fields += [
                    f"{name}.{f.name}" for f in model._fields.values()
                    if f.groups and word.search(f.groups) and not f.inherited]
        parts = [
            (_("Pantallas"), [f"{v.name} ({v.model})" if v.model else v.name for v in views]),
            (_("Menús"), menus.mapped("complete_name")),
            (_("Acciones"), actions.mapped("name")),
            (_("Automatizaciones"), servers.mapped("name")),
            (_("Campos"), sorted(set(used_fields))),
            (_("Otros grupos que lo incluyen"), self.sudo().search(
                [("implied_ids", "in", group.ids)]).mapped("full_name")),
        ]
        return [(label, names) for label, names in parts if names]

    def _compute_soles_usage(self):
        roles = self.env["soles.access.role"].sudo().search([])
        for group in self:
            group.soles_role_ids = roles.filtered(
                lambda r: group.id in r.group_ids.ids or group.id in r.module_ids.group_id.ids)
            group.soles_usage = "\n".join(
                f"{label} ({len(names)}): {', '.join(names[:12])}{'…' if len(names) > 12 else ''}"
                for label, names in group._soles_references()) or False

    def _compute_soles_overridden(self):
        """Los grupos suman: si otro del mismo usuario da más, este no limita nada."""
        labels = dict(OPERATIONS)
        for group in self.sudo():
            users, found = group.users.filtered(lambda u: not u.share), {}
            for access in group.model_access:
                missing = [op for op, _l in OPERATIONS if not access[f"perm_{op}"]]
                if not access.perm_read or not missing or not users:
                    continue
                for other in access.search([
                        ("model_id", "=", access.model_id.id), ("group_id", "!=", group.id),
                        ("group_id.users", "in", users.ids)]):
                    more = [labels[op] for op in missing if other[f"perm_{op}"]]
                    if more:
                        found.setdefault(other.group_id, set()).add(
                            f"{access.model_id.name} ({', '.join(more).lower()})")
            for rule in group.rule_groups.filtered(
                    lambda r: (r.domain_force or "").replace(" ", "") not in EVERYTHING):
                for other in rule.search([
                        ("model_id", "=", rule.model_id.id), ("groups.users", "in", users.ids),
                        ("id", "!=", rule.id)]):
                    if (other.domain_force or "").replace(" ", "") in EVERYTHING:
                        for giver in (other.groups - group).filtered(lambda g: g.users & users):
                            found.setdefault(giver, set()).add(
                                _("%s (todos los registros)", rule.model_id.name))
            lines = []
            for other, models_ in sorted(found.items(), key=lambda i: -len(i[0].users & users)):
                names = sorted(models_)
                lines.append(_(
                    "%(group)s, en %(count)s de %(total)s usuarios: %(what)s", group=other.full_name,
                    count=len(other.users & users), total=len(users),
                    what=", ".join(names[:5]) + ("…" if len(names) > 5 else "")))
            group.soles_overridden = "\n".join(lines[:8]) or False

    # ------------------------------------------------------------------ limpieza
    def _soles_require_cleaning(self):
        if not self.env["soles.access.tools"]._is_system():
            raise AccessError(_("Solo un administrador del sistema puede limpiar grupos."))
        for group in self:
            if not group.soles_custom:
                raise UserError(_(
                    "«%s» viene con Odoo o con un módulo: es solo de consulta. Al actualizarlo, sus "
                    "permisos regresarían.", group.sudo().full_name))

    def write(self, vals):
        # Desde la sección Grupos: respaldo antes y roles en orden después.
        if not self.env.context.get("soles_group_review") or set(vals) <= {"soles_automatic"}:
            res = super().write(vals)
            if "soles_automatic" in vals:
                self.env.registry.clear_cache()
            return res
        self._soles_require_cleaning()
        backup = self.env["soles.access.group.backup"]._take(self, _("Antes de cambiarlo"))
        res = super().write(vals)
        backup._log_difference()
        self.env.registry.clear_cache()
        users = self.sudo().users | backup.user_ids
        users._soles_sync()
        return res

    def action_soles_to_role(self):
        """Pasa a un rol a quienes tienen este grupo."""
        self.ensure_one()
        return self.env["soles.access.assign"]._open(users=self.sudo().users.filtered(
            lambda u: not u.share and u.active))

    def action_soles_archive(self):
        """Apaga un grupo que ya nadie usa. No lo borra."""
        self._soles_require_cleaning()
        for group in self.sudo():
            users = group.users.filtered(lambda u: not u.share)
            if users:
                raise UserError(_(
                    "Todavía lo tienen %s usuarios. Pásalos a un rol o quítalos antes.", len(users)))
            uses = [f"{label}: {', '.join(names[:5])}" for label, names in group._soles_references()]
            if group.soles_role_ids:
                uses.append(_("Roles: %s", ", ".join(group.soles_role_ids.mapped("name"))))
            if uses:
                raise UserError(_("Todavía se usa en:\n%s", "\n".join(uses)))
            self.env["soles.access.group.backup"]._take(group, _("Antes de archivarlo"))
            group.model_access.write({"active": False})
            group.soles_archived = True
            self.env["soles.access.log"]._add("config", _("Se archivó el grupo «%s».", group.full_name))
        self.env.registry.clear_cache()
        return True


class SolesAccessGroupBackup(models.Model):
    _name = "soles.access.group.backup"
    _description = "Respaldo de un grupo"
    _order = "id desc"
    _rec_name = "group_id"

    date = fields.Datetime("Fecha", default=fields.Datetime.now, required=True)
    group_id = fields.Many2one("res.groups", "Grupo", required=True, ondelete="cascade", index=True)
    author_id = fields.Many2one("res.users", "Hecho por", default=lambda self: self.env.uid)
    reason = fields.Char("Motivo")
    user_ids = fields.Many2many("res.users", string="Usuarios que tenía", context={"active_test": False})
    implied_ids = fields.Many2many("res.groups", string="Grupos que incluía")
    data = fields.Json()
    was_archived = fields.Boolean()

    @api.model
    def _take(self, groups, reason):
        names = [f"perm_{op}" for op, _l in OPERATIONS]
        return self.sudo().create([{
            "group_id": group.id, "reason": reason, "was_archived": group.soles_archived,
            "user_ids": [(6, 0, group.with_context(active_test=False).users.ids)],
            "implied_ids": [(6, 0, group.implied_ids.ids)],
            "data": [dict({name: a[name] for name in names}, active=a.active, name=a.name,
                          model=a.model_id.model)
                     for a in group.with_context(active_test=False).soles_all_access_ids],
        } for group in groups.sudo()])

    def _state(self):
        now = {(a.name, a.model_id.model): (a.active, *(a[f"perm_{op}"] for op, _l in OPERATIONS))
               for a in self.group_id.sudo().with_context(active_test=False).soles_all_access_ids}
        old = {(a["name"], a["model"]): (a["active"], *(a[f"perm_{op}"] for op, _l in OPERATIONS))
               for a in self.data or []}
        return old, now

    def _log_difference(self):
        label = self.env["soles.access.tools"]._model_label
        for rec in self:
            old, now = rec._state()
            changed = sorted({label(key[1]) for key in set(old) | set(now) if old.get(key) != now.get(key)})
            out = rec.user_ids - rec.group_id.sudo().with_context(active_test=False).users
            text = [_("Grupo «%s».", rec.group_id.sudo().full_name)]
            if changed:
                text.append(_("Cambió el acceso a: %s", ", ".join(changed)))
            if out:
                text.append(_("Usuarios quitados: %s", ", ".join(out.mapped("name"))))
            self.env["soles.access.log"]._add("config", " ".join(text))

    def action_restore(self):
        """Regresa accesos, usuarios y grupos incluidos a como estaban."""
        self.group_id._soles_require_cleaning()
        Access = self.env["ir.model.access"].sudo()
        for rec in self.sudo():
            group = rec.group_id.with_context(active_test=False)
            self._take(group, _("Antes de restaurar"))
            left = {(a.name, a.model_id.model): a for a in group.soles_all_access_ids}
            for line in rec.data or []:
                values = {key: line[key] for key in line if key.startswith("perm_") or key == "active"}
                access = left.pop((line["name"], line["model"]), None)
                if access:
                    access.write(values)
                elif line["model"] in self.env:
                    Access.create({"name": line["name"], "group_id": group.id,
                                   "model_id": self.env["ir.model"]._get_id(line["model"]), **values})
            for access in left.values():
                access.active = False
            group.write({"implied_ids": [(6, 0, rec.implied_ids.ids)],
                         "users": [(6, 0, rec.user_ids.ids)], "soles_archived": rec.was_archived})
            self.env["soles.access.log"]._add(
                "restore", _("Se restauró el grupo «%s».", group.full_name))
            self.env.registry.clear_cache()
            rec.user_ids._soles_sync()
        return True
