from odoo import api, fields, models

from .access_tools import USAGE_MODELS


class SolesAccessSuggestion(models.Model):
    _name = "soles.access.suggestion"
    _description = "Permiso sin uso"
    _order = "role_id, model_name"

    role_id = fields.Many2one("soles.access.role", "Rol", required=True, ondelete="cascade")
    model_name = fields.Char("Registro", required=True)
    user_count = fields.Integer("Usuarios que pueden crear")
    days = fields.Integer("Días revisados")
    group_names = fields.Char("Permisos que lo dan")

    @api.model
    def _refresh(self):
        """Marca lo que un rol permite crear y nadie creó en el periodo."""
        self.sudo().search([]).unlink()
        tools_ = self.env["soles.access.tools"]
        days = int(self.env["ir.config_parameter"].sudo().get_param(
            "soles_access.usage_days", "180"))
        for role in self.env["soles.access.role"].sudo().search([]):
            users = role.assignment_ids.filtered(
                lambda a: a.is_enabled and a.user_id.soles_managed).user_id
            if not users:
                continue
            access = tools_._access_map(role.effective_group_ids)
            for name in USAGE_MODELS:
                if name not in self.env or "create" not in access.get(name, ()):
                    continue
                if any(tools_._usage(user, name, days) for user in users):
                    continue
                rules = self.env["ir.model.access"].sudo().search([
                    ("model_id.model", "=", name), ("perm_create", "=", True),
                    ("group_id", "in", role.effective_group_ids.ids)])
                self.sudo().create({
                    "role_id": role.id, "model_name": tools_._model_label(name),
                    "user_count": len(users), "days": days,
                    "group_names": ", ".join(sorted(set(rules.group_id.mapped("full_name")))),
                })

    @api.model
    def action_refresh(self):
        self.env["res.users"]._soles_require_manager()
        self._refresh()
        return self.env["ir.actions.act_window"]._for_xml_id(
            "soles_access.action_access_suggestion")
