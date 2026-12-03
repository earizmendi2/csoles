from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    soles_hide_prices_public = fields.Boolean(related="website_id.soles_hide_prices_public", readonly=False)
    soles_require_approved_partner = fields.Boolean(related="website_id.soles_require_approved_partner",
                                                    readonly=False)
