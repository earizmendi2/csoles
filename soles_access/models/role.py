from odoo import _, api, fields, models, tools
from odoo.exceptions import UserError, ValidationError

from .access_tools import MODE
from .profile import QUICK

BASIC = "basico"


def _normalize(text):
    return " ".join((text or "").split()).casefold()


class SolesAccessRole(models.Model):
    _name = "soles.access.role"
    _description = "Rol de acceso"
    _order = "sequence, name"

    name = fields.Char("Rol", required=True)
    code = fields.Char("Código", copy=False, readonly=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean("Activo", default=True)
    description = fields.Text("Para qué es")
    parent_id = fields.Many2one(
        "soles.access.role", "Basado en", ondelete="restrict", index=True,
        default=lambda self: self._basic_role(),
        help="Hereda todos sus permisos. Aquí solo se configura lo que cambia.")
    child_ids = fields.One2many("soles.access.role", "parent_id", "Roles que se basan en este")
    module_ids = fields.One2many("soles.access.module", "role_id", "Módulos", copy=True)
    screen_ids = fields.One2many("soles.access.screen", "role_id", "Pantallas", copy=True)
    group_ids = fields.Many2many(
        "res.groups", string="Otros permisos de Odoo", domain=[("soles_archived", "=", False)],
        help="Solo para lo que no se resuelve con módulos y pantallas, como los grupos que usan "
             "las automatizaciones (Precio A, B o C).")
    inherited_group_ids = fields.Many2many(
        "res.groups", string="Heredados del rol base", compute="_compute_groups")
    effective_group_ids = fields.Many2many(
        "res.groups", string="Permisos de Odoo que resultan", compute="_compute_groups")
    group_id = fields.Many2one(
        "res.groups", "Grupo propio", readonly=True, copy=False, ondelete="set null",
        help="Lo administra el módulo: da el acceso a los datos que piden las pantallas.")
    quick_print = fields.Selection(MODE, "Imprimir")
    quick_export = fields.Selection(MODE, "Exportar")
    quick_import = fields.Selection(MODE, "Importar")
    quick_cog = fields.Selection(MODE, "Engrane")
    quick_actions = fields.Selection(MODE, "Acciones del engrane")
    quick_archive = fields.Selection(MODE, "Archivar")
    quick_duplicate = fields.Selection(MODE, "Duplicar")
    job_ids = fields.Many2many(
        "hr.job", string="Puestos", copy=False,
        help="«Asignar por puesto» da este rol a quien tenga uno de estos puestos.")
    assigned_user_ids = fields.One2many("res.users", "soles_role_id", "Asignados")
    user_ids = fields.Many2many(
        "res.users", string="Usuarios", compute="_compute_user_ids", inverse="_inverse_user_ids",
        copy=False, help="Agregar aquí asigna el rol al guardar.")
    user_count = fields.Integer("Número de usuarios", compute="_compute_user_ids")

    _sql_constraints = [("code_uniq", "unique(code)", "El código del rol ya existe.")]

    @api.depends("assigned_user_ids")
    def _compute_user_ids(self):
        for role in self:
            role.user_ids = role.sudo().assigned_user_ids
            role.user_count = len(role.user_ids)

    def _inverse_user_ids(self):
        basic = self._basic_role()
        for role, wanted in [(role, role.user_ids) for role in self]:
            current = role.sudo().assigned_user_ids
            (wanted - current)._soles_apply(role)
            (current - wanted)._soles_apply(basic)

    @api.depends("group_ids", "parent_id", "module_ids.mode", "module_ids.menu_id", "quick_export")
    def _compute_groups(self):
        Profile = self.env["soles.access.profile"]
        for role in self:
            chain = role._chain()
            role.inherited_group_ids = (chain - role).sudo().group_ids
            role.effective_group_ids = Profile._base_groups(Profile._config(role), chain)

    # ------------------------------------------------------------------ jerarquía
    def _chain(self):
        """Del rol más general al más específico."""
        chain, role = [], self
        while role and role not in chain:
            chain.insert(0, role)
            role = role.parent_id
        return self.browse().concat(*chain) if chain else self

    def _descendants(self):
        found = pending = self
        while pending:
            pending = self.sudo().with_context(active_test=False).search(
                [("parent_id", "in", pending.ids), ("id", "not in", found.ids)])
            found |= pending
        return found

    @api.constrains("parent_id")
    def _check_parent(self):
        if self._has_cycle():
            raise ValidationError(_("Un rol no puede basarse en sí mismo."))
        if self.filtered(lambda r: r.code == BASIC and r.parent_id):
            raise ValidationError(_("El acceso básico es el punto de partida: no se basa en otro rol."))

    @api.constrains("job_ids", "active")
    def _check_jobs(self):
        for role in self.filtered("active"):
            for other in self.search([("id", "!=", role.id), ("job_ids", "in", role.job_ids.ids)]):
                raise ValidationError(_(
                    "El puesto «%(job)s» ya está en el rol «%(role)s».",
                    job=(other.job_ids & role.job_ids)[0].name, role=other.name))

    @api.constrains("group_ids")
    def _check_groups(self):
        portal = self.env.ref("base.group_portal") | self.env.ref("base.group_public")
        tools_ = self.env["soles.access.tools"]
        for role in self:
            if tools_._closure(role.group_ids) & portal:
                raise ValidationError(_("Los roles son solo para usuarios internos."))

    def _require_can_manage(self):
        """Tampoco se puede usar ni cambiar un rol que da más de lo que uno tiene."""
        tools_ = self.env["soles.access.tools"]
        if not tools_._is_system():
            for role in self:
                tools_._require_can_grant(role.sudo().effective_group_ids)

    @api.model
    def _basic_role(self):
        role = self.sudo().with_context(active_test=False).search([("code", "=", BASIC)], limit=1)
        return role or self.sudo().create({
            "code": BASIC, "name": _("Acceso básico"), "sequence": 1, "parent_id": False,
            "description": _("Lo mínimo de un usuario interno. Es la base de los demás roles."),
            "quick_print": "allow", "quick_cog": "allow", "quick_actions": "allow",
            "quick_duplicate": "allow", "quick_export": "deny", "quick_import": "deny",
            "quick_archive": "deny"})

    # ------------------------------------------------------------------ escritura
    @api.model_create_multi
    def create(self, vals_list):
        roles = super().create(vals_list)
        roles._require_can_manage()
        for role in roles:
            self.env["soles.access.log"]._add("config", _("Se creó el rol «%s».", role.name))
        self.env["soles.access.profile"]._changed(roles=roles)
        return roles

    def write(self, vals):
        watched = {"parent_id", "group_ids", "active", *(f"quick_{cap}" for cap, _l in QUICK)}
        if set(vals) - {"group_id", "sequence"}:
            self._require_can_manage()
        if vals.get("active") is False and self.filtered(lambda r: r.code == BASIC):
            raise UserError(_("El acceso básico no se puede archivar."))
        if vals.get("active") is False and self.sudo().assigned_user_ids:
            raise UserError(_("El rol está en uso. Asigna otro a sus usuarios antes de archivarlo."))
        before = {role.id: role._describe() for role in self}
        res = super().write(vals)
        if watched & set(vals):
            self._require_can_manage()
            for role in self:
                changes = [text for text in role._describe() if text not in before[role.id]]
                if changes:
                    self.env["soles.access.log"]._add("config", _(
                        "Rol «%(role)s». %(text)s", role=role.name, text="; ".join(changes)))
        if (watched | {"name"}) & set(vals):
            self.env["soles.access.profile"]._changed(roles=self)
        return res

    def _describe(self):
        self.ensure_one()
        mode = dict(MODE)
        parts = [f"{self._fields[f'quick_{cap}'].string}: "
                 f"{mode.get(self[f'quick_{cap}'], _('según el rol base'))}" for cap, _l in QUICK]
        parts.append(_("Basado en: %s", self.parent_id.name or _("ninguno")))
        parts.append(_("Otros permisos: %s", ", ".join(
            self.sudo().group_ids.mapped("full_name")) or _("ninguno")))
        return parts

    @api.ondelete(at_uninstall=False)
    def _unlink_unused(self):
        for role in self.sudo().with_context(active_test=False):
            if role.code == BASIC:
                raise UserError(_("El acceso básico no se puede borrar."))
            if role.assigned_user_ids or role.child_ids - self:
                raise UserError(_("El rol «%s» está en uso.", role.name))

    def unlink(self):
        groups = self.sudo().group_id
        res = super().unlink()
        self.env["soles.access.profile"]._drop_technical(groups)
        self.env.registry.clear_cache()
        return res

    def copy_data(self, default=None):
        return [dict(vals, name=_("%s (copia)", role.name))
                for role, vals in zip(self, super().copy_data(default=default))]

    @api.model
    def _sync_all(self):
        """En cada actualización del módulo: las vistas pudieron cambiar."""
        self._basic_role()
        self.env["soles.access.element"]._refresh_catalog()
        self.env["soles.access.profile"]._changed(
            roles=self.sudo().with_context(active_test=False).search([]))

    # ------------------------------------------------------------------ puestos
    @api.model
    def _role_for_employee(self, employee):
        """Rol del puesto. Usa el puesto de Empleados y, si falta, el texto del cargo."""
        roles = self.sudo().search([("job_ids", "!=", False)])
        employee = employee.sudo()
        if employee.job_id:
            return roles.filtered(lambda r: employee.job_id in r.job_ids)[:1]
        title = _normalize(employee.job_title)
        if not title:
            return roles.browse()
        return roles.filtered(lambda r: title in [_normalize(j.name) for j in r.job_ids])[:1]



class SolesAccessModule(models.Model):
    _name = "soles.access.module"
    _description = "Módulo de un rol"
    _order = "role_id, menu_sequence, id"
    _rec_name = "menu_id"

    role_id = fields.Many2one("soles.access.role", "Rol", required=True, ondelete="cascade", index=True)
    menu_id = fields.Many2one(
        "ir.ui.menu", "Módulo", required=True, ondelete="cascade",
        context={"ir.ui.menu.full_list": True}, help="Un módulo completo, o un submenú para ocultarlo.")
    menu_sequence = fields.Integer(related="menu_id.sequence", store=True)
    mode = fields.Selection(MODE, "Acceso", required=True, default="allow")
    _sql_constraints = [("module_uniq", "unique(role_id, menu_id)", "El módulo ya está en el rol.")]

    @api.model
    def _full_groups(self, menu):
        """Grupos de Odoo que abren el módulo completo: el nivel más alto de su aplicación."""
        return self.env["res.groups"].sudo().browse(self._full_group_ids(menu.id))

    @api.model
    @tools.ormcache("menu_id")
    def _full_group_ids(self, menu_id):
        menu = self.env["ir.ui.menu"].sudo().with_context(
            **{"ir.ui.menu.full_list": True, "active_test": False}).browse(menu_id)
        if not menu or menu.parent_id or self._only_system(menu):
            return ()  # un submenú solo se oculta; no da permisos
        Groups, ref = self.env["res.groups"].sudo(), self.env.ref
        origins = Groups._soles_origins()
        hidden = ref("base.module_category_hidden", raise_if_not_found=False)
        never = (ref("base.group_system") | ref("base.group_erp_manager")
                 | ref("base.group_user") | ref("base.group_no_one"))

        def usable(groups):
            """De Odoo, no hechos a mano: una copia recortada no es el módulo completo."""
            groups = groups.filtered(lambda g: not g.share) - never
            return groups.filtered(lambda g: g.id in origins) or groups

        def by_category(groups):
            return groups.filtered(lambda g: g.category_id and g.category_id != hidden)

        # Un menú puede estar abierto también a otras aplicaciones (Ventas, a Inventario). La suya
        # es la de grupos de su propio módulo o, si no hay, la que más se repite en sus submenús.
        top = by_category(usable(menu.groups_id)).category_id
        count = {}
        for item in menu.search([("id", "child_of", menu.ids)]):
            for group in by_category(usable(item.groups_id)):
                if not top or group.category_id in top:
                    count.setdefault(group.category_id, []).append(group)
        result = Groups
        if count:
            module = (menu.get_external_id().get(menu.id) or "").split(".")[0]
            category = max(count, key=lambda c: (
                any(origins.get(g.id) == module for g in count[c]), len(count[c]), -c.id))
            openers = Groups.concat(*count[category])
            levels = usable(Groups.search([("category_id", "=", category.id)])).filtered(
                lambda g: (g | g.trans_implied_ids) & openers)
            result = levels - levels.trans_implied_ids
        if menu.groups_id and ref("base.group_user") not in menu.groups_id \
                and not (result | result.trans_implied_ids) & menu.groups_id:
            result |= usable(menu.groups_id).sorted(lambda g: (len(g.trans_implied_ids), g.id))[:1]
        return tuple(result.ids)

    @api.model
    def _only_system(self, menu):
        """Módulos que Odoo solo abre a administradores del sistema: un rol no los da por el menú."""
        groups = menu.sudo().groups_id
        return bool(groups) and groups <= (
            self.env.ref("base.group_system") | self.env.ref("base.group_erp_manager")).sudo()

    @api.constrains("menu_id", "mode")
    def _check_menu(self):
        for line in self:
            if line.mode == "allow":
                if line.menu_id.sudo().parent_id:
                    raise ValidationError(_("Los submenús solo se ocultan. Da acceso al módulo."))
                if self._only_system(line.menu_id):
                    raise ValidationError(_(
                        "«%s» solo lo abre un administrador del sistema. Darlo aquí también daría "
                        "acceso a Ajustes.", line.menu_id.sudo().name))
                self.env["soles.access.tools"]._require_can_grant(self._full_groups(line.menu_id))

    def _log(self, text):
        for line in self:
            self.env["soles.access.log"]._add("config", _(
                "Módulo «%(m)s» del rol «%(r)s»: %(t)s", m=line.menu_id.sudo().name, r=line.role_id.name,
                t=text or (_("acceso completo") if line.mode == "allow" else _("sin acceso"))))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._log(None)
        self.env["soles.access.profile"]._changed(roles=lines.role_id)
        return lines

    def write(self, vals):
        res = super().write(vals)
        self._log(None)
        self.env["soles.access.profile"]._changed(roles=self.role_id)
        return res

    def unlink(self):
        roles = self.role_id
        self._log(_("se quitó de la lista"))
        res = super().unlink()
        self.env["soles.access.profile"]._changed(roles=roles)
        return res
