from odoo import _, api, fields, models


class SolesPartnerLevel(models.Model):
    """Nivel del cliente para una categoría (ej. Gold en Módulos, Silver en Inversores).

    Si el producto pertenece a varias categorías asignadas (padre e hija),
    gana la categoría más profunda. Si no hay ninguna, se usa el nivel por
    defecto del cliente.
    """

    _name = "soles.partner.level"
    _description = "Nivel del cliente por categoría"
    _order = "partner_id, categ_id"

    partner_id = fields.Many2one("res.partner", string="Cliente", required=True,
                                 ondelete="cascade", index=True,
                                 domain=[("is_company", "=", True)])
    categ_id = fields.Many2one("product.category", string="Categoría", required=True,
                               ondelete="cascade")
    level_id = fields.Many2one("soles.customer.level", string="Nivel", required=True,
                               ondelete="restrict")
    depth = fields.Integer(compute="_compute_depth", store=True)

    _sql_constraints = [
        ("partner_categ_uniq", "unique(partner_id, categ_id)",
         "El cliente ya tiene un nivel asignado para esa categoría."),
    ]

    @api.depends("categ_id", "categ_id.parent_path")
    def _compute_depth(self):
        for rec in self:
            rec.depth = (rec.categ_id.parent_path or "").count("/")

    @api.depends("partner_id", "categ_id", "level_id")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = _("%(categ)s: %(level)s",
                                 categ=rec.categ_id.display_name, level=rec.level_id.name)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records.partner_id._soles_ensure_pricelist()
        records._soles_log("created")
        return records

    def write(self, vals):
        old = {rec.id: (rec.categ_id.display_name, rec.level_id.name) for rec in self}
        res = super().write(vals)
        for rec in self:
            categ, level = old[rec.id]
            if (categ, level) != (rec.categ_id.display_name, rec.level_id.name):
                rec.partner_id.message_post(body=_(
                    "Nivel por categoría cambiado: %(old_c)s → %(old_l)s  ⇒  %(c)s → %(l)s",
                    old_c=categ, old_l=level, c=rec.categ_id.display_name, l=rec.level_id.name))
        return res

    def unlink(self):
        self._soles_log("removed")
        return super().unlink()

    def _soles_log(self, action):
        for rec in self:
            msg = _("Nivel asignado: %(c)s → %(l)s") if action == "created" else \
                _("Nivel eliminado: %(c)s → %(l)s")
            rec.partner_id.message_post(body=msg % {
                "c": rec.categ_id.display_name, "l": rec.level_id.name})
