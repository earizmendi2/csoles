from odoo import _, api, fields, models, tools
from odoo.exceptions import UserError


# Botón que ejecuta cada candado. Permitirlo en la pantalla del rol también abre el candado.
BUTTONS = {
    "stock_validate": ("stock.picking", "button_validate"),
    "stock_scrap": ("stock.scrap", "action_validate"),
    "invoice_customer": ("account.move", "action_post"),
    "invoice_vendor": ("account.move", "action_post"),
    "journal_entry": ("account.move", "action_post"),
    "payment": ("account.payment", "action_post"),
    "purchase_confirm": ("purchase.order", "button_confirm"),
}


class SolesAccessOperation(models.Model):
    _name = "soles.access.operation"
    _description = "Candado de acción crítica"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    name = fields.Char("Acción", required=True, readonly=True)
    code = fields.Char("Código", required=True, readonly=True, index=True)
    area = fields.Char("Área", readonly=True)
    mode = fields.Selection(
        [
            ("off", "Apagado"),
            ("managed", "Solo usuarios con rol"),
            ("all", "Todos los usuarios internos"),
        ],
        "Aplica a", required=True, default="managed",
        help="Con 'Solo usuarios con rol' quienes aún no tienen rol siguen como hoy.",
    )
    role_ids = fields.Many2many(
        "soles.access.role", "soles_access_role_operation_rel", "operation_id", "role_id",
        string="Roles autorizados",
    )
    _sql_constraints = [("code_uniq", "unique(code)", "El código del candado ya existe.")]

    @api.model
    @tools.ormcache("code")
    def _get_mode(self, code):
        return self.sudo().search([("code", "=", code)], limit=1).mode or "off"

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        self.env.registry.clear_cache()
        return res

    def write(self, vals):
        if {"code", "name"} & set(vals) and not self.env.su:
            raise UserError(_("Solo se puede cambiar a quién aplica el candado."))
        before = {op.id: op.mode for op in self}
        res = super().write(vals)
        self.env.registry.clear_cache()
        for op in self:
            if "mode" in vals and before[op.id] != op.mode:
                labels = dict(self._fields["mode"].selection)
                self.env["soles.access.log"]._add(
                    "config",
                    _("Candado «%(op)s»: %(a)s → %(b)s", op=op.name,
                      a=labels[before[op.id]], b=labels[op.mode]),
                )
        return res

    @api.model
    def _check(self, code, warehouses=None):
        """Lanza un error si el usuario actual no puede ejecutar la acción.

        Se revisa al usuario real aunque el código corra con sudo(). El proceso
        automático de Odoo (OdooBot) y los usuarios de portal no se revisan.
        """
        if self.env.uid == api.SUPERUSER_ID:
            return
        mode = self._get_mode(code)
        user = self.env.user.sudo()
        if mode == "off" or not user._is_internal():
            return
        if mode == "managed" and not user.soles_managed:
            return
        operation = self.sudo().search([("code", "=", code)], limit=1)
        allowed = code in BUTTONS and self.env["soles.access.screen"]._user_allows(*BUTTONS[code])
        if not allowed and operation not in user._soles_enabled_roles().operation_ids:
            self.env["soles.access.log"]._add_blocked(operation.name)
            raise UserError(_(
                "Tu rol no permite: %(op)s.\n\nSi lo necesitas para tu trabajo, "
                "solicítalo a TI.", op=operation.name,
            ))
        if warehouses and user.soles_warehouse_ids:
            outside = warehouses.sudo() - user.soles_warehouse_ids
            if outside:
                self.env["soles.access.log"]._add_blocked(
                    _("%(op)s en %(wh)s", op=operation.name, wh=", ".join(outside.mapped("name")))
                )
                raise UserError(_(
                    "Solo puedes hacerlo en tus almacenes. Este movimiento es de: %s",
                    ", ".join(outside.mapped("name")),
                ))


class SolesAccessConflict(models.Model):
    _name = "soles.access.conflict"
    _description = "Funciones incompatibles"
    _order = "id"

    name = fields.Char("Riesgo", required=True)
    operation_a_id = fields.Many2one(
        "soles.access.operation", "Quien puede", required=True, ondelete="cascade")
    operation_b_id = fields.Many2one(
        "soles.access.operation", "No debería también", required=True, ondelete="cascade")
    active = fields.Boolean("Activo", default=True)

    @api.model
    def _find(self, operations):
        return self.sudo().search([]).filtered(
            lambda c: c.operation_a_id in operations and c.operation_b_id in operations
        )
