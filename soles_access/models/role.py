from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .roles_data import ROLES


def _normalize(text):
    return " ".join((text or "").split()).casefold()


class SolesAccessRole(models.Model):
    _name = "soles.access.role"
    _description = "Rol de acceso"
    _order = "sequence, name"

    name = fields.Char("Rol", required=True)
    code = fields.Char("Código", copy=False)
    sequence = fields.Integer(default=10)
    active = fields.Boolean("Activo", default=True)
    description = fields.Text("Para qué es")
    is_extra = fields.Boolean(
        "Complemento",
        help="Se agrega a mano sobre el rol del puesto. Nunca se asigna solo.",
    )
    job_ids = fields.Many2many(
        "hr.job", string="Puestos",
        help="Quien tenga uno de estos puestos recibe este rol.",
    )
    group_ids = fields.Many2many("res.groups", string="Permisos")
    group_id = fields.Many2one(
        "res.groups", "Grupo propio", readonly=True, copy=False, ondelete="set null",
        help="Lo administra el módulo: da la lectura de las pantallas de solo consulta.")
    effective_group_ids = fields.Many2many(
        "res.groups", string="Permisos efectivos", compute="_compute_effective_group_ids",
        help="Incluye los que cada permiso trae por dentro.",
    )
    operation_ids = fields.Many2many(
        "soles.access.operation", "soles_access_role_operation_rel", "role_id", "operation_id",
        string="Acciones críticas permitidas",
    )
    can_export = fields.Boolean(
        "Exportar", compute="_compute_can_export", inverse="_inverse_can_export",
        help="Es el permiso «Exportar» de Odoo. Incluye descargar la tabla dinámica.")
    can_import = fields.Boolean("Importar Excel y CSV")
    can_print = fields.Boolean("Imprimir", default=True)
    can_cog = fields.Boolean("Ver el engrane", default=True)
    can_actions = fields.Boolean("Usar las acciones del engrane", default=True)
    can_archive = fields.Boolean("Archivar y desarchivar")
    can_duplicate = fields.Boolean("Duplicar", default=True)
    screen_ids = fields.One2many("soles.access.screen", "role_id", "Pantallas")
    user_ids = fields.Many2many(
        "res.users", string="Usuarios", compute="_compute_user_ids", inverse="_inverse_user_ids",
        help="Agregar aquí asigna el rol en ese momento.")
    assignment_ids = fields.One2many("soles.access.assignment", "role_id", string="Asignaciones")
    user_count = fields.Integer("Número de usuarios", compute="_compute_user_count")
    conflict_text = fields.Text("Funciones incompatibles", compute="_compute_conflict_text")
    note = fields.Text("Pendientes", help="Grupos o puestos que no se encontraron en esta base.")

    _sql_constraints = [("code_uniq", "unique(code)", "El código del rol ya existe.")]

    @api.depends("group_ids", "group_ids.trans_implied_ids", "group_id")
    def _compute_effective_group_ids(self):
        base = self.env.ref("base.group_user")
        tools_ = self.env["soles.access.tools"]
        for role in self:
            role.effective_group_ids = tools_._closure(role.group_ids | role.group_id | base)

    @api.depends("group_ids", "group_ids.trans_implied_ids")
    def _compute_can_export(self):
        group = self.env.ref("base.group_allow_export")
        for role in self:
            role.can_export = group in role.effective_group_ids

    def _inverse_can_export(self):
        group = self.env.ref("base.group_allow_export")
        for role in self:
            if role.can_export:
                role.group_ids |= group
                continue
            role.group_ids -= group
            if group in role.effective_group_ids:
                raise ValidationError(_("Otro permiso del rol ya incluye exportar. Quítalo primero."))

    @api.onchange("is_extra")
    def _onchange_is_extra(self):
        """Un complemento solo da lo que se marca a propósito."""
        if self.is_extra:
            self.can_print = self.can_cog = self.can_actions = self.can_duplicate = False

    def _compute_user_count(self):
        for role in self:
            role.user_count = len(role.user_ids)

    @api.depends("assignment_ids", "assignment_ids.origin", "assignment_ids.user_id.soles_managed")
    def _compute_user_ids(self):
        for role in self:
            role.user_ids = role.sudo().assignment_ids.filtered(
                lambda a: a.is_enabled and a.user_id.soles_managed
                and a.origin == ("manual" if role.is_extra else "job")).user_id

    def _inverse_user_ids(self):
        basic = self._basic_role()
        for role in self:
            wanted = role.user_ids
            origin = "manual" if role.is_extra else "job"
            current = role.sudo().assignment_ids.filtered(
                lambda a: a.origin == origin and a.user_id.soles_managed)
            removed = current.filtered(lambda a: a.user_id not in wanted)
            if role.is_extra:
                (wanted - current.user_id)._soles_add_extra(role)
                removed.unlink()
                continue
            for user in wanted - current.user_id:
                user._soles_apply(role)
            for user in removed.user_id:
                user._soles_apply(basic)

    @api.depends("operation_ids")
    def _compute_conflict_text(self):
        for role in self:
            conflicts = self.env["soles.access.conflict"]._find(role.operation_ids)
            role.conflict_text = "\n".join(conflicts.mapped("name")) or False

    @api.constrains("job_ids", "is_extra", "active")
    def _check_jobs(self):
        for role in self.filtered("active"):
            if role.is_extra and role.job_ids:
                raise ValidationError(_("Un complemento no puede tener puestos."))
            for other in self.search([("id", "!=", role.id), ("job_ids", "in", role.job_ids.ids)]):
                raise ValidationError(_(
                    "El puesto «%(job)s» ya está en el rol «%(role)s».",
                    job=(other.job_ids & role.job_ids)[0].name, role=other.name,
                ))

    @api.constrains("group_ids")
    def _check_groups(self):
        tools_ = self.env["soles.access.tools"]
        portal = self.env.ref("base.group_portal") | self.env.ref("base.group_public")
        for role in self:
            closure = tools_._closure(role.group_ids)
            if closure & portal:
                raise ValidationError(_("Los roles son solo para usuarios internos."))
        self._check_critical()

    def _check_critical(self):
        """Evita que un administrador de accesos se dé permisos de administrador."""
        if self.env.uid == api.SUPERUSER_ID or self.env.user.has_group("base.group_system"):
            return
        tools_ = self.env["soles.access.tools"]
        critical = tools_._critical_groups()
        for role in self:
            if tools_._closure(role.group_ids) & critical:
                raise ValidationError(_(
                    "Solo un administrador del sistema puede manejar el rol «%s», porque "
                    "incluye permisos de administración.", role.name,
                ))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("is_extra"):
                for name in ("can_print", "can_cog", "can_actions", "can_duplicate"):
                    vals.setdefault(name, False)
        roles = super().create(vals_list)
        self.env.registry.clear_cache()
        for role in roles:
            self.env["soles.access.log"]._add("config", _("Se creó el rol «%s».", role.name))
        return roles

    def write(self, vals):
        self._check_critical()
        before = {role.id: (role.group_ids, role.operation_ids) for role in self}
        flags = [name for name in vals if name.startswith("can_") and name != "can_export"]
        res = super().write(vals)
        self.env.registry.clear_cache()
        for role in self if flags else ():
            self.env["soles.access.log"]._add("config", _(
                "Rol «%(role)s». %(text)s", role=role.name, text=", ".join(
                    f"{self._fields[n].string}: {_('sí') if role[n] else _('no')}" for n in flags)))
        if {"group_ids", "operation_ids", "active"} & set(vals):
            for role in self:
                old_groups, old_ops = before[role.id]
                changes = [
                    (_("Permisos agregados"), role.group_ids - old_groups),
                    (_("Permisos quitados"), old_groups - role.group_ids),
                    (_("Acciones agregadas"), role.operation_ids - old_ops),
                    (_("Acciones quitadas"), old_ops - role.operation_ids),
                ]
                text = "; ".join(
                    f"{label}: {', '.join(recs.mapped('display_name'))}"
                    for label, recs in changes if recs)
                self.env["soles.access.log"]._add(
                    "config", _("Rol «%(role)s». %(text)s", role=role.name, text=text))
            self._sync_read_access()
            self.with_context(active_test=False).assignment_ids.user_id._soles_sync()
        return res

    def unlink(self):
        groups = self.group_id.sudo()
        res = super().unlink()
        self._drop_technical(groups)
        return res

    # ------------------------------------------------------------------ lectura automática
    @api.model
    def _drop_technical(self, groups):
        self.env["ir.model.access"].sudo().search([("group_id", "in", groups.ids)]).unlink()
        self.env["ir.rule"].sudo().search([("groups", "in", groups.ids)]).unlink()
        groups.unlink()

    def _sync_read_access(self):
        """Da a cada rol la lectura que piden sus pantallas de solo consulta.

        Se calcula con la vista real: lo que se ve en pantalla se puede leer; lo que la vista
        pide pero no muestra se abre vacío, para que no salga error ni se expongan datos.
        """
        tools_ = self.env["soles.access.tools"]
        Screen = self.env["soles.access.screen"]
        Model = self.env["ir.model"]
        base = self.env.ref("base.group_user")
        for role in self.sudo():
            own = tools_._closure(role.group_ids | base)
            access = tools_._access_map(own)
            wanted = {}
            for screen in role.screen_ids.filtered(lambda s: s.mode == "readonly"):
                wanted[screen.model] = True
                for comodel, shown in Screen._visible_relations(screen.model, own)[0].items():
                    if not self.env[comodel]._transient and not self.env[comodel]._abstract:
                        wanted[comodel] = wanted.get(comodel, False) or shown
            wanted = {m: shown for m, shown in wanted.items() if "read" not in access.get(m, ())}
            if not wanted and not role.group_id:
                continue
            if not role.group_id:
                role.group_id = self.env["res.groups"].sudo().create({
                    "name": f"Rol: {role.name}",
                    "category_id": self.env.ref("soles_access.module_category_access").id,
                    "comment": "Lo administra Accesos Soles. No editar a mano.",
                })
            group = role.group_id
            current = {a.model_id.model: a for a in self.env["ir.model.access"].sudo().search(
                [("group_id", "=", group.id)])}
            rules = {r.model_id.model: r for r in self.env["ir.rule"].sudo().search(
                [("groups", "in", group.ids)])}
            for name in set(current) - set(wanted):
                current[name].unlink()
            for name in set(rules) - {m for m, shown in wanted.items() if not shown}:
                rules[name].unlink()
            for name, shown in wanted.items():
                if name not in current:
                    self.env["ir.model.access"].sudo().create({
                        "name": f"soles_access {role.name}: {name}",
                        "model_id": Model._get_id(name), "group_id": group.id, "perm_read": True,
                        "perm_write": False, "perm_create": False, "perm_unlink": False})
                if not shown and name not in rules:
                    self.env["ir.rule"].sudo().create({
                        "name": f"soles_access {role.name}: {name} sin datos",
                        "model_id": Model._get_id(name), "groups": [(6, 0, group.ids)],
                        "domain_force":
                            f"[(1, '=', 1)] if user._soles_reads_elsewhere('{name}') else [(0, '=', 1)]"})
            role.with_context(active_test=False).assignment_ids.user_id._soles_sync()

    @api.model
    def _sync_all_read_access(self):
        """En cada actualización del módulo: las vistas pudieron cambiar."""
        self.env["soles.access.screen"]._refresh_catalog()
        self.search([])._sync_read_access()

    @api.ondelete(at_uninstall=False)
    def _unlink_unused(self):
        for role in self.sudo():
            if role.assignment_ids.filtered(lambda a: a.user_id.soles_managed):
                raise UserError(_("El rol «%s» está en uso. Reasigna a sus usuarios antes.", role.name))

    @api.model
    def _basic_role(self):
        role = self.sudo().with_context(active_test=False).search([("code", "=", "basico")], limit=1)
        return role or self.sudo().create({"code": "basico", "name": _("Acceso básico"), "sequence": 1})

    # ------------------------------------------------------------------ puestos
    @api.model
    def _role_for_employee(self, employee):
        """Rol del puesto. Usa el puesto de Empleados y, si falta, el texto del cargo."""
        roles = self.sudo().search([("is_extra", "=", False)])
        employee = employee.sudo()
        if employee.job_id:
            return roles.filtered(lambda r: employee.job_id in r.job_ids)[:1]
        title = _normalize(employee.job_title)
        if not title:
            return roles.browse()
        return roles.filtered(lambda r: title in [_normalize(j.name) for j in r.job_ids])[:1]

    # ------------------------------------------------------------------ botones
    def action_add_screen(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": _("Agregar pantalla"),
            "res_model": "soles.access.screen.open", "view_mode": "form",
            "views": [(False, "form")], "target": "new",
            "context": {"default_role_id": self.id},
        }

    def action_assign(self):
        """Asignación masiva a este rol."""
        self.ensure_one()
        return self.env["soles.access.assign"]._open(role=self)

    def action_propose_groups(self):
        """Propone los permisos que comparten todos los usuarios del puesto.

        Quita los de administrador; sirve de punto de partida, no de resultado final.
        """
        self.env["res.users"]._soles_require_manager()
        tools_ = self.env["soles.access.tools"]
        for role in self:
            if role.group_ids:
                raise UserError(_("El rol ya tiene permisos. Quítalos si quieres una propuesta nueva."))
            users = self.env["hr.employee"].sudo().search(
                [("job_id", "in", role.job_ids.ids), ("user_id", "!=", False)]).user_id
            if not users:
                raise UserError(_("No hay usuarios con los puestos de este rol."))
            common = users[0].groups_id
            for user in users[1:]:
                common &= user.groups_id
            base = tools_._closure(self.env.ref("base.group_user"))
            admin_names = ("administrator", "administrador", "settings", "ajustes", "access rights")
            common = common - base - tools_._automatic_groups() - tools_._critical_groups()
            common = common.filtered(
                lambda g: not any(n in (g.with_context(lang="en_US").name or "").lower()
                                  for n in admin_names))
            # Se deja solo el permiso más alto de cada cadena.
            role.group_ids = common.filtered(
                lambda g: not any(g in other.trans_implied_ids for other in common - g))
        return True

    # ------------------------------------------------------------------ carga
    @api.model
    def _load_initial_roles(self):
        jobs = self.env["hr.job"].sudo().with_context(active_test=False).search([])
        for data in ROLES:
            if self.with_context(active_test=False).search_count([("code", "=", data["code"])]):
                continue
            groups, missing = self.env["res.groups"], []
            for xmlid, label in data["groups"]:
                group = self.env.ref(xmlid, raise_if_not_found=False)
                if group:
                    groups |= group
                else:
                    missing.append(_("Permiso no encontrado: %s", label))
            found = self.env["hr.job"]
            for title in data.get("jobs", []):
                match = jobs.filtered(lambda j: _normalize(j.name) == _normalize(title))
                found |= match
                if not match:
                    missing.append(_("Puesto no encontrado: %s", title))
            operations = self.env["soles.access.operation"].search(
                [("code", "in", data.get("operations", []))])
            self.create({
                "code": data["code"], "name": data["name"], "sequence": data["sequence"],
                "description": data["description"], "is_extra": data.get("extra", False),
                "group_ids": [(6, 0, groups.ids)], "job_ids": [(6, 0, found.ids)],
                "operation_ids": [(6, 0, operations.ids)], "note": "\n".join(missing) or False,
                "can_archive": data.get("can_archive", False),
            })._load_initial_screens()

    def _load_initial_screens(self):
        """Agrega las pantallas de arranque del rol, sin tocar las que ya tenga."""
        Element = self.env["soles.access.element"]
        initial = {data["code"]: data.get("screens", []) for data in ROLES}
        for role in self:
            for model, mode, buttons in initial.get(role.code, []):
                if model not in self.env:
                    continue
                allow = Element._scan(model).filtered(
                    lambda e: e.kind == "button" and e.technical in buttons)
                screen = role.screen_ids.filtered(lambda s: s.model == model)
                if screen:
                    screen.allow_element_ids |= allow - screen.hide_element_ids
                else:
                    self.env["soles.access.screen"].create({
                        "role_id": role.id, "model_id": self.env["ir.model"]._get_id(model),
                        "mode": mode, "allow_element_ids": [(6, 0, allow.ids)]})
