from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

MANAGER = "soles_access.group_access_manager"


class ResUsers(models.Model):
    _inherit = "res.users"

    soles_managed = fields.Boolean(
        "Controlado por rol", copy=False, readonly=True, groups=MANAGER,
        help="Sus permisos son exactamente los de sus roles.")
    soles_assignment_ids = fields.One2many(
        "soles.access.assignment", "user_id", "Roles", copy=False, groups=MANAGER)
    soles_role_id = fields.Many2one(
        "soles.access.role", "Rol", compute="_compute_soles_role", inverse="_inverse_soles_role",
        store=True, copy=False, domain=[("is_extra", "=", False)], groups=MANAGER,
        help="Se aplica al guardar. Reemplaza los permisos que tenga el usuario.")
    soles_extra_ids = fields.Many2many(
        "soles.access.role", string="Complementos", compute="_compute_soles_extra",
        inverse="_inverse_soles_extra", domain=[("is_extra", "=", True)], groups=MANAGER)
    soles_warehouse_ids = fields.Many2many(
        "stock.warehouse", "soles_access_user_warehouse_rel", "user_id", "warehouse_id",
        string="Almacenes que puede operar", copy=False, groups=MANAGER,
        help="Vacío: todos. Limita validar movimientos, desechos y ajustes.")
    soles_job = fields.Char(
        "Puesto", compute="_compute_soles_info", search="_search_soles_job", groups=MANAGER)
    soles_suggested_role_id = fields.Many2one(
        "soles.access.role", "Rol según su puesto", compute="_compute_soles_info", groups=MANAGER)
    soles_role_names = fields.Char("Roles vigentes", compute="_compute_soles_info", groups=MANAGER)
    soles_conflicts = fields.Text(
        "Funciones incompatibles", compute="_compute_soles_info", groups=MANAGER)

    def _compute_soles_info(self):
        Role = self.env["soles.access.role"]
        employees = self.env["hr.employee"].sudo().search([("user_id", "in", self.ids)])
        by_user = {}
        for employee in employees:
            by_user.setdefault(employee.user_id.id, employee)
        for user in self:
            employee = by_user.get(user.id)
            user.soles_job = employee and (employee.job_id.name or employee.job_title) or False
            user.soles_suggested_role_id = Role._role_for_employee(employee) if employee else False
            roles = user.sudo()._soles_enabled_roles()
            user.soles_role_names = ", ".join(roles.mapped("name")) or False
            conflicts = self.env["soles.access.conflict"]._find(roles.operation_ids)
            user.soles_conflicts = "\n".join(conflicts.mapped("name")) or False

    @api.model
    def _search_soles_job(self, operator, value):
        employees = self.env["hr.employee"].sudo().search(
            ["|", ("job_id.name", operator, value), ("job_title", operator, value)])
        return [("id", "in", employees.user_id.ids)]

    @api.depends("soles_managed", "soles_assignment_ids.role_id", "soles_assignment_ids.origin")
    def _compute_soles_role(self):
        for user in self:
            user.soles_role_id = user.soles_managed and user.sudo().soles_assignment_ids.filtered(
                lambda a: a.origin == "job").role_id[:1]

    def _inverse_soles_role(self):
        # Se guarda antes: aplicar un rol recalcula el campo.
        for user, role in [(user, user.soles_role_id) for user in self]:
            user._soles_apply(role or self.env["soles.access.role"]._basic_role())

    @api.depends("soles_assignment_ids.role_id", "soles_assignment_ids.origin")
    def _compute_soles_extra(self):
        for user in self:
            user.soles_extra_ids = user.sudo().soles_assignment_ids.filtered(
                lambda a: a.origin == "manual" and a.is_enabled).role_id

    def _inverse_soles_extra(self):
        for user, wanted in [(user, user.soles_extra_ids) for user in self]:
            current = user.sudo().soles_assignment_ids.filtered(
                lambda a: a.origin == "manual" and a.is_enabled)
            added = wanted - current.role_id
            current.filtered(lambda a: a.role_id not in wanted).unlink()
            for role in added:
                user._soles_add_extra(role)

    def _soles_add_extra(self, role):
        """Agrega un complemento sin fechas."""
        self._soles_require_manager()
        Assignment = self.env["soles.access.assignment"].sudo()
        for user in self:
            old = Assignment.search([("user_id", "=", user.id), ("role_id", "=", role.id)])
            if old:
                old.filtered(lambda a: a.origin == "manual").write({"date_from": False, "date_to": False})
            else:
                role._check_critical()
                Assignment.create({"user_id": user.id, "role_id": role.id, "origin": "manual"})

    def _soles_reads_elsewhere(self, model_name):
        """¿Puede leer el modelo por un permiso que no sea el grupo propio de un rol?"""
        own = self.env["soles.access.role"].sudo().with_context(active_test=False).search([]).group_id
        return bool(self.env["ir.model.access"].sudo().search_count([
            ("model_id.model", "=", model_name), ("perm_read", "=", True),
            "|", ("group_id", "=", False), ("group_id", "in", (self.sudo().groups_id - own).ids)]))

    # ------------------------------------------------------------------ apoyo
    @api.model
    def _soles_require_manager(self):
        if self.env.uid != api.SUPERUSER_ID and not self.env.user.has_group(MANAGER):
            raise AccessError(_("Solo un administrador de accesos puede hacer esto."))

    def _soles_enabled_roles(self):
        return self.sudo().soles_assignment_ids.filtered("is_enabled").role_id

    def _soles_expected_groups(self, roles=None):
        """Permisos exactos: los de sus roles más los que Odoo maneja solo."""
        self.ensure_one()
        tools_ = self.env["soles.access.tools"]
        roles = self._soles_enabled_roles() if roles is None else roles.sudo()
        base = self.env.ref("base.group_user").sudo()
        automatic = self.sudo().groups_id & tools_._automatic_groups()
        return tools_._closure(roles.group_ids | roles.group_id | base) | automatic

    def _soles_write_groups(self, groups):
        self.ensure_one()
        user = self.sudo().with_context(soles_access_sync=True)
        user.write({"groups_id": [(6, 0, groups.ids)]})
        self._soles_check_last_admin()

    def _soles_check_last_admin(self):
        system = self.env.ref("base.group_system")
        self.env.flush_all()
        if not self.sudo().search_count([
            ("groups_id", "in", system.ids), ("id", "!=", api.SUPERUSER_ID), ("share", "=", False),
        ]):
            raise UserError(_("Este cambio dejaría al sistema sin ningún administrador."))

    def _soles_sync(self, kind="sync"):
        """Iguala los permisos con los roles. Ignora a quien no está controlado por rol."""
        for user in self.sudo().filtered("soles_managed"):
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

    def _soles_apply(self, role, reason=None):
        """Respalda, asigna el rol principal y pone al usuario bajo control por rol."""
        self.ensure_one()
        self._soles_require_manager()
        role._check_critical()
        user = self.sudo()
        critical = self.env["soles.access.tools"]._critical_groups()
        if user.groups_id & critical and not (
                self.env.uid == api.SUPERUSER_ID or self.env.user.has_group("base.group_system")):
            raise UserError(_("Solo un administrador del sistema puede cambiar a %s.", user.name))
        self.env["soles.access.snapshot"].sudo().create({
            "user_id": user.id, "group_ids": [(6, 0, user.groups_id.ids)],
            "was_managed": user.soles_managed, "reason": reason or _("Antes de aplicar «%s»", role.name),
        })
        user._soles_set_job_role(role)
        user.soles_managed = True
        self.env["soles.access.log"]._add("apply", _("Rol: %s", role.name), user)
        user._soles_sync("apply")

    def _soles_set_job_role(self, role):
        """Cambia el rol principal; los complementos puestos a mano se conservan."""
        self.ensure_one()
        assignments = self.sudo().soles_assignment_ids
        (assignments.filtered(lambda a: a.origin == "job" and a.role_id != role)).unlink()
        current = self.sudo().soles_assignment_ids.filtered(lambda a: a.role_id == role)
        if current:
            current.write({"origin": "job", "date_from": False, "date_to": False})
        else:
            self.env["soles.access.assignment"].sudo().create(
                {"user_id": self.id, "role_id": role.id, "origin": "job"})

    def _soles_update_from_job(self, employee):
        """Reacciona a un cambio de puesto en Empleados."""
        self.ensure_one()
        user = self.sudo()
        if user.share or user.id == api.SUPERUSER_ID:
            return
        params = self.env["ir.config_parameter"].sudo()
        automatic = params.get_param("soles_access.auto_new_users") == "True"
        if not user.soles_managed and not (automatic and not user.login_date):
            return
        role = self.env["soles.access.role"]._role_for_employee(employee)
        if not role:
            role = self.env["soles.access.role"].sudo().search([("code", "=", "basico")], limit=1)
            self.env["soles.access.log"]._add("warning", _(
                "El puesto «%s» no tiene rol. Queda con acceso básico.",
                employee.job_id.name or employee.job_title or _("sin puesto")), user)
        if not role or role == user.soles_assignment_ids.filtered(
                lambda a: a.origin == "job").role_id and user.soles_managed:
            return
        self.env["soles.access.snapshot"].sudo().create({
            "user_id": user.id, "group_ids": [(6, 0, user.groups_id.ids)],
            "was_managed": user.soles_managed, "reason": _("Cambio de puesto"),
        })
        user._soles_set_job_role(role)
        user.soles_managed = True
        user._soles_sync("apply")

    # ------------------------------------------------------------------ escritura
    def write(self, vals):
        touches_groups = "groups_id" in vals or any(
            key.startswith(("in_group_", "sel_groups_")) for key in vals)
        check = touches_groups and not self.env.context.get("soles_access_sync") \
            and self.env.uid != api.SUPERUSER_ID
        res = super().write(vals)
        if "soles_managed" in vals:
            self.env.registry.clear_cache()
        if check:
            for user in self.sudo().filtered("soles_managed"):
                if user.groups_id != user._soles_expected_groups():
                    raise UserError(_(
                        "Los permisos de %(user)s los controla su rol (%(roles)s).\n\n"
                        "Cambia el rol o agrégale un complemento en Accesos Soles.",
                        user=user.name, roles=user.soles_role_names or _("Acceso básico")))
        return res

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
        self._soles_require_manager()
        for user in self.sudo().filtered("soles_managed"):
            user.soles_managed = False
            self.env["soles.access.log"]._add(
                "config", _("Dejó de estar controlado por rol. Conserva sus permisos actuales."), user)
        return True

    # ------------------------------------------------------------------ tareas
    @api.model
    def _cron_soles_access(self):
        """Vence permisos temporales y corrige cambios hechos fuera del rol."""
        users = self.sudo().search([("soles_managed", "=", True)])
        for user in users:
            user._soles_sync("drift")
        self.env["soles.access.screen"]._refresh_catalog()
        for employee in self.env["hr.employee"].sudo().with_context(active_test=False).search(
                [("active", "=", False), ("user_id.active", "=", True), ("user_id.share", "=", False)]):
            user = employee.user_id
            if self.env["hr.employee"].sudo().search_count([("user_id", "=", user.id)]):
                continue
            text = _("El empleado está archivado, pero su usuario sigue activo.")
            recent = self.env["soles.access.log"].sudo().search_count(
                [("user_id", "=", user.id), ("kind", "=", "warning"), ("detail", "=", text)])
            if not recent:
                self.env["soles.access.log"]._add("warning", text, user)
