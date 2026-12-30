from odoo import models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def button_confirm(self):
        self.env["soles.access.operation"]._check("purchase_confirm")
        return super().button_confirm()

    def button_approve(self, force=False):
        self.env["soles.access.operation"]._check("purchase_confirm")
        return super().button_approve(force=force)
