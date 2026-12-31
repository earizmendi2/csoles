from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SolesAccessAssignment(models.Model):
    _name = "soles.access.assignment"
    _description = "Rol asignado a un usuario"
    _order = "user_id, origin, id"
    _rec_name = "role_id"

    user_id = fields.Many2one(
        "res.users", "Usuario", required=True, ondelete="cascade", index=True,
        domain=[("share", "=", False)])
    role_id = fields.Many2one("soles.access.role", "Rol", required=True, ondelete="restrict")
    origin = fields.Selection(
        [("job", "Por puesto"), ("manual", "A mano")], "Origen", default="manual",
        required=True, readonly=True)
    date_from = fields.Date("Desde")
    date_to = fields.Date("Hasta")
    reason = fields.Char("Motivo")
    is_enabled = fields.Boolean("Vigente", compute="_compute_is_enabled")

    _sql_constraints = [
        ("user_role_uniq", "unique(user_id, role_id)", "El usuario ya tiene ese rol."),
        ("dates_ok", "CHECK(date_to IS NULL OR date_from IS NULL OR date_to >= date_from)",
         "La fecha final debe ser posterior a la inicial."),
    ]

    @api.depends("date_from", "date_to", "role_id.active")
    def _compute_is_enabled(self):
        today = fields.Date.context_today(self)
        for rec in self:
            rec.is_enabled = (
                rec.role_id.active
                and (not rec.date_from or rec.date_from <= today)
                and (not rec.date_to or rec.date_to >= today)
            )

    @api.constrains("user_id")
    def _check_user(self):
        for rec in self:
            if rec.user_id.id == api.SUPERUSER_ID or rec.user_id.share:
                raise ValidationError(_("Los roles son solo para usuarios internos."))

    @api.constrains("date_to", "reason", "origin")
    def _check_reason(self):
        for rec in self:
            if rec.origin == "manual" and rec.date_to and not rec.reason:
                raise ValidationError(_("Escribe el motivo del permiso temporal."))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records.role_id._check_critical()
        self.env.registry.clear_cache()
        records.user_id._soles_sync()
        return records

    def write(self, vals):
        users = self.user_id
        self.role_id._check_critical()
        res = super().write(vals)
        self.role_id._check_critical()
        self.env.registry.clear_cache()
        (users | self.user_id)._soles_sync()
        return res

    def unlink(self):
        users = self.user_id
        self.role_id._check_critical()
        res = super().unlink()
        self.env.registry.clear_cache()
        users.exists()._soles_sync()
        return res
