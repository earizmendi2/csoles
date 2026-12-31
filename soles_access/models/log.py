import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class SolesAccessLog(models.Model):
    _name = "soles.access.log"
    _description = "Bitácora de accesos"
    _order = "id desc"

    date = fields.Datetime("Fecha", default=fields.Datetime.now, required=True)
    kind = fields.Selection(
        [
            ("apply", "Rol aplicado"),
            ("sync", "Permisos actualizados"),
            ("drift", "Cambio fuera del rol corregido"),
            ("blocked", "Acción bloqueada"),
            ("restore", "Respaldo restaurado"),
            ("config", "Configuración"),
            ("warning", "Aviso"),
        ],
        "Tipo", required=True,
    )
    user_id = fields.Many2one("res.users", "Usuario", ondelete="set null", index=True)
    author_id = fields.Many2one(
        "res.users", "Hecho por", ondelete="set null", default=lambda self: self.env.uid
    )
    detail = fields.Text("Detalle")

    def write(self, vals):
        raise UserError(_("La bitácora no se puede modificar."))

    @api.ondelete(at_uninstall=False)
    def _unlink_never(self):
        raise UserError(_("La bitácora no se puede borrar."))

    @api.model
    def _add(self, kind, detail, user=None):
        return self.sudo().create({
            "kind": kind, "detail": detail, "user_id": user.id if user else False,
            "author_id": self.env.uid,
        })

    @api.model
    def _add_blocked(self, detail):
        """Se guarda en otra transacción: la del usuario se revierte por el error."""
        try:
            with self.env.registry.cursor() as cr:
                self.with_env(self.env(cr=cr))._add("blocked", detail, self.env.user)
        except Exception:  # la bitácora nunca debe impedir el bloqueo
            _logger.warning("No se pudo guardar el intento bloqueado: %s", detail, exc_info=True)


class SolesAccessSnapshot(models.Model):
    _name = "soles.access.snapshot"
    _description = "Respaldo de permisos"
    _order = "id desc"

    date = fields.Datetime("Fecha", default=fields.Datetime.now, required=True)
    user_id = fields.Many2one("res.users", "Usuario", required=True, ondelete="cascade", index=True)
    group_ids = fields.Many2many("res.groups", string="Grupos que tenía")
    was_managed = fields.Boolean("Ya tenía rol")
    reason = fields.Char("Motivo")

    def action_restore(self):
        """Devuelve los permisos del respaldo y deja al usuario fuera de los roles."""
        self.env["res.users"]._soles_require_manager()
        for snap in self.sudo():
            critical = self.env["soles.access.tools"]._critical_groups()
            if snap.group_ids & critical and not self.env.user.has_group("base.group_system"):
                raise UserError(_("Solo un administrador del sistema puede restaurar este respaldo."))
            user = snap.user_id
            user.soles_managed = False
            user._soles_write_groups(snap.group_ids)
            self.env["soles.access.log"]._add(
                "restore", _("Se restauró el respaldo del %s.", snap.date), user
            )
        return True
