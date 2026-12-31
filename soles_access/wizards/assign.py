from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SolesAccessAssign(models.TransientModel):
    _name = "soles.access.assign"
    _description = "Asignar rol"

    by_job = fields.Selection(
        [("role", "El mismo rol a todos"), ("job", "A cada quien el rol de su puesto")],
        "Qué asignar", default="role", required=True)
    role_id = fields.Many2one("soles.access.role", "Rol")
    user_ids = fields.Many2many("res.users", string="Usuarios", domain=[("share", "=", False)])
    summary = fields.Text("Resumen", compute="_compute_summary")

    @api.model
    def _open(self, users=None, role=None, by_job=False):
        self.env["res.users"]._soles_require_manager()
        if by_job:
            pending = self.env["res.users"].sudo().search([
                ("share", "=", False), ("soles_managed", "=", False), ("id", "!=", api.SUPERUSER_ID)])
            users = pending.filtered("soles_suggested_role_id")
        wizard = self.create({
            "by_job": "job" if by_job else "role", "role_id": role.id if role else False,
            "user_ids": [(6, 0, users.ids if users else [])]})
        return {
            "type": "ir.actions.act_window", "name": _("Asignar rol"), "res_model": self._name,
            "res_id": wizard.id, "view_mode": "form", "views": [(False, "form")], "target": "new",
        }

    def _plan(self):
        """[(usuario, rol)] de lo que se va a asignar."""
        users = self.user_ids.sudo()
        if self.by_job == "job":
            return [(user, user.soles_suggested_role_id) for user in users]
        return [(user, self.role_id) for user in users]

    @api.depends("by_job", "role_id", "user_ids")
    def _compute_summary(self):
        critical = self.env["soles.access.tools"]._critical_groups()
        for wizard in self:
            counts, without, admins = {}, [], []
            for user, role in wizard._plan():
                if role:
                    counts[role.name] = counts.get(role.name, 0) + 1
                    if user.groups_id & critical and not role.effective_group_ids & critical:
                        admins.append(user.name)
                elif wizard.by_job == "job":
                    without.append(user.name)
            text = [f"{name}: {count}" for name, count in sorted(counts.items())]
            if without:
                text.append(_("Su puesto no tiene rol, no cambian: %s", ", ".join(without)))
            if admins:
                text.append(_("Hoy son administradores y dejarán de serlo: %s", ", ".join(admins)))
            wizard.summary = "\n".join(text) or False

    def action_apply(self):
        self.ensure_one()
        self.env["res.users"]._soles_require_manager()
        plan = [(user, role) for user, role in self._plan() if role]
        if not plan:
            raise UserError(_("Elige al menos un usuario y un rol."))
        for user, role in plan:
            user = user.with_env(self.env)
            if role.is_extra:
                user._soles_add_extra(role.with_env(self.env))
            else:
                user._soles_apply(role.with_env(self.env))
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {
                "type": "success", "message": _("Rol asignado a %s usuarios.", len(plan)),
                "next": {"type": "ir.actions.client", "tag": "soft_reload"}},
        }
