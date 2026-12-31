from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

MANAGER = "soles_access.group_access_manager"


class ResUsers(models.Model):
    _inherit = "res.users"

    soles_role_id = fields.Many2one(
        "soles.access.role", "Rol", copy=False, index=True, ondelete="restrict", groups=MANAGER,
        help="Se aplica al guardar y reemplaza los permisos que tenga el usuario.")
    soles_exception_ids = fields.One2many(
        "soles.access.exception", "user_id", "Excepciones", copy=False, groups=MANAGER)
    soles_exception_count = fields.Integer(
        "Número de excepciones", compute="_compute_soles_exception_count", groups=MANAGER)
    soles_group_id = fields.Many2one(
        "res.groups", "Grupo propio", copy=False, readonly=True, ondelete="set null", groups=MANAGER,
        help="Lo administra el módulo: da los datos que piden sus excepciones.")
    soles_job = fields.Char(
        "Puesto", compute="_compute_soles_info", search="_search_soles_job", groups=MANAGER)
    soles_suggested_role_id = fields.Many2one(
        "soles.access.role", "Rol según su puesto", compute="_compute_soles_info", groups=MANAGER)

    @api.depends("soles_exception_ids.is_current")
    def _compute_soles_exception_count(self):
        for user in self:
            user.soles_exception_count = len(user.sudo()._soles_exceptions())

    def _compute_soles_info(self):
        Role = self.env["soles.access.role"]
        by_user = {}
        for employee in self.env["hr.employee"].sudo().search([("user_id", "in", self.ids)]):
            by_user.setdefault(employee.user_id.id, employee)
        for user in self:
            employee = by_user.get(user.id)
            user.soles_job = employee and (employee.job_id.name or employee.job_title) or False
            user.soles_suggested_role_id = Role._role_for_employee(employee) if employee else False

    @api.model
    def _search_soles_job(self, operator, value):
        employees = self.env["hr.employee"].sudo().search(
            ["|", ("job_id.name", operator, value), ("job_title", operator, value)])
        return [("id", "in", employees.user_id.ids)]

    # ------------------------------------------------------------------ apoyo
    @api.model
    def _soles_require_manager(self):
        if self.env.uid != api.SUPERUSER_ID and not self.env.user.has_group(MANAGER):
            raise AccessError(_("Solo un administrador de accesos puede hacer esto."))

    def _soles_require_can_change(self):
        """Un administrador de accesos no puede cambiar a un administrador del sistema."""
        self._soles_require_manager()
        if not self.env["soles.access.tools"]._is_system():
            system = self.env.ref("base.group_system")
            for user in self.sudo().filtered(lambda u: system in u.groups_id):
                raise UserError(_("Solo un administrador del sistema puede cambiar a %s.", user.name))

    def _soles_exceptions(self):
        """Vigentes, de la más vieja a la más nueva."""
        return self.sudo().soles_exception_ids.filtered(lambda e: e._is_valid_today()).sorted("id")

    def _soles_reads_elsewhere(self, model_name):
        """¿Puede leer el modelo por un permiso que no sea una lectura «sin datos» del módulo?"""
        user = self.sudo()
        empty = self.env["ir.rule"].sudo().search([
            ("model_id.model", "=", model_name), ("groups", "in", (
                self.env["soles.access.role"].sudo().with_context(active_test=False).search([]).group_id
                | user.soles_group_id).ids)]).groups
        return bool(self.env["ir.model.access"].sudo().search_count([
            ("model_id.model", "=", model_name), ("perm_read", "=", True),
            "|", ("group_id", "=", False), ("group_id", "in", (user.groups_id - empty).ids)]))

    def _soles_expected_groups(self):
        """Permisos exactos: rol, excepciones y los que Odoo maneja solo."""
        self.ensure_one()
        user, Profile = self.sudo(), self.env["soles.access.profile"]
        role = user.soles_role_id
        config = Profile._config(role, user._soles_exceptions())
        groups = Profile._base_groups(config, role._chain()) | role.group_id | user.soles_group_id
        automatic = user.groups_id & self.env["soles.access.tools"]._automatic_groups()
        return self.env["soles.access.tools"]._closure(groups) | automatic

    def _soles_sync_own_group(self):
        """Los datos que piden las excepciones de esta persona, sin tocar a su rol."""
        self.ensure_one()
        user, Profile = self.sudo(), self.env["soles.access.profile"]
        role, exceptions, wanted = user.soles_role_id, user._soles_exceptions(), {}
        if role and exceptions:
            config = Profile._config(role, exceptions)
            wanted = Profile._wanted_access(config, Profile._base_groups(config, role._chain()))
            plain = Profile._config(role)
            by_role = Profile._wanted_access(plain, Profile._base_groups(plain, role._chain()))
            wanted = {
                model: (perms, shown) for model, (perms, shown) in wanted.items()
                if model not in by_role or perms - by_role[model][0] or shown and not by_role[model][1]}
        group = Profile._sync_group(user.soles_group_id, _("Excepciones: %s", user.name), wanted)
        if user.soles_group_id != group:
            user.with_context(soles_access_sync=True).soles_group_id = group

    def _soles_write_groups(self, groups):
        self.ensure_one()
        self.sudo().with_context(soles_access_sync=True).write({"groups_id": [(6, 0, groups.ids)]})
        self.env.flush_all()
        if not self.sudo().search_count([
                ("groups_id", "in", self.env.ref("base.group_system").ids),
                ("id", "!=", api.SUPERUSER_ID), ("share", "=", False)]):
            raise UserError(_("Este cambio dejaría al sistema sin ningún administrador."))

    def _soles_sync(self, kind="sync"):
        """Iguala los permisos con el rol. Ignora a quien no tiene rol."""
        for user in self.sudo().filtered("soles_role_id"):
            user._soles_sync_own_group()
            expected, current = user._soles_expected_groups(), user.groups_id
            if expected == current:
                continue
            user._soles_write_groups(expected)
            text = []
            if expected - current:
                text.append(_("Agregados: %s", ", ".join((expected - current).mapped("full_name"))))
            if current - expected:
                text.append(_("Quitados: %s", ", ".join((current - expected).mapped("full_name"))))
            self.env["soles.access.log"]._add(kind, "\n".join(text), user)

    def _soles_backup(self, reason):
        self.env["soles.access.snapshot"].sudo().create([{
            "user_id": user.id, "group_ids": [(6, 0, user.groups_id.ids)],
            "role_id": user.soles_role_id.id, "reason": reason} for user in self.sudo()])

    def _soles_apply(self, role, reason=None):
        """Respalda, asigna el rol y deja exactamente sus permisos."""
        self._soles_require_can_change()
        role._require_can_manage()
        for user in self.sudo():
            if user.share or user.id == api.SUPERUSER_ID:
                raise UserError(_("Los roles son solo para usuarios internos."))
            user._soles_backup(reason or _("Antes de aplicar «%s»", role.name))
            user.with_context(soles_access_sync=True).write({"soles_role_id": role.id})
            self.env["soles.access.log"]._add("apply", _("Rol: %s", role.name), user)
        self.env.registry.clear_cache()
        self._soles_sync("apply")

    def _soles_update_from_job(self, employee):
        """Reacciona a un cambio de puesto en Empleados."""
        self.ensure_one()
        user, Role = self.sudo(), self.env["soles.access.role"].sudo()
        if user.share or user.id == api.SUPERUSER_ID:
            return
        automatic = self.env["ir.config_parameter"].sudo().get_param(
            "soles_access.auto_new_users") == "True"
        if not user.soles_role_id and not (automatic and not user.login_date):
            return
        role = Role._role_for_employee(employee)
        if not role:
            role = Role._basic_role()
            self.env["soles.access.log"]._add("warning", _(
                "El puesto «%s» no tiene rol. Queda con acceso básico.",
                employee.job_id.name or employee.job_title or _("sin puesto")), user)
        if role != user.soles_role_id:
            user.with_user(api.SUPERUSER_ID)._soles_apply(role, _("Cambio de puesto"))

    # ------------------------------------------------------------------ escritura
    def write(self, vals):
        if self.env.context.get("soles_access_sync"):
            res = super().write(vals)
            if "soles_role_id" in vals:
                self.env.registry.clear_cache()
            return res
        vals = dict(vals)
        change_role = "soles_role_id" in vals
        role = self.env["soles.access.role"].browse(vals.pop("soles_role_id", False) or [])
        touches_groups = "groups_id" in vals or any(
            key.startswith(("in_group_", "sel_groups_")) for key in vals)
        res = super().write(vals) if vals else True
        if touches_groups and self.env.uid != api.SUPERUSER_ID:
            for user in self.sudo().filtered("soles_role_id"):
                if user.groups_id != user._soles_expected_groups():
                    raise UserError(_(
                        "Los permisos de %(user)s los controla su rol (%(role)s).\n\n"
                        "Cambia el rol o agrega una excepción en Accesos Soles.",
                        user=user.name, role=user.soles_role_id.name))
        if change_role:
            changed = self.sudo().filtered(lambda u: u.soles_role_id != role).with_env(self.env)
            changed._soles_apply(role or role._basic_role())
        return res

    @api.model_create_multi
    def create(self, vals_list):
        roles = [vals.pop("soles_role_id", False) for vals in vals_list]
        users = super().create(vals_list)
        for user, role in zip(users, roles):
            if role:
                user._soles_apply(self.env["soles.access.role"].browse(role))
        return users

    # ------------------------------------------------------------------ botones
    def action_soles_assign(self):
        """Asignar rol a los usuarios marcados en la lista."""
        return self.env["soles.access.assign"]._open(users=self)

    @api.model
    def action_soles_assign_by_job(self):
        """Asignar a cada quien el rol de su puesto."""
        return self.env["soles.access.assign"]._open(by_job=True)

    def action_soles_release(self):
        """Deja de controlar al usuario. Conserva los permisos que tiene en este momento."""
        self._soles_require_can_change()
        for user in self.sudo().filtered("soles_role_id"):
            user._soles_backup(_("Antes de dejarlo sin rol"))
            user.soles_exception_ids.unlink()
            role = user.soles_role_id
            user.with_context(soles_access_sync=True).write({"soles_role_id": False})
            self.env["soles.access.log"]._add("config", _(
                "Se le quitó el rol «%s». Conserva sus permisos actuales.", role.name), user)
        self.env.registry.clear_cache()
        return True

    # ------------------------------------------------------------------ tareas
    @api.model
    def _cron_soles_access(self):
        """Termina excepciones vencidas y corrige cambios hechos fuera del rol."""
        self.env["soles.access.exception"]._expire()
        self.env["soles.access.element"]._refresh_catalog()
        self.sudo().search([("soles_role_id", "!=", False)])._soles_sync("drift")
        Employee, Log = self.env["hr.employee"].sudo(), self.env["soles.access.log"].sudo()
        for employee in Employee.with_context(active_test=False).search(
                [("active", "=", False), ("user_id.active", "=", True), ("user_id.share", "=", False)]):
            user = employee.user_id
            if Employee.search_count([("user_id", "=", user.id)]):
                continue
            text = _("El empleado está archivado, pero su usuario sigue activo.")
            if not Log.search_count(
                    [("user_id", "=", user.id), ("kind", "=", "warning"), ("detail", "=", text)]):
                Log._add("warning", text, user)
