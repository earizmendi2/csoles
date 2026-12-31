from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _post(self, soft=True):
        # Los asientos automáticos (costo, pagos) no pasan por aquí: son de tipo «entry».
        check = self.env["soles.access.operation"]._check
        if self.filtered(lambda m: m.is_sale_document(include_receipts=True)):
            check("invoice_customer")
        if self.filtered(lambda m: m.is_purchase_document(include_receipts=True)):
            check("invoice_vendor")
        return super()._post(soft=soft)

    def action_post(self):
        if self.filtered(lambda m: m.move_type == "entry" and not m.origin_payment_id):
            self.env["soles.access.operation"]._check("journal_entry")
        return super().action_post()


class AccountPayment(models.Model):
    _inherit = "account.payment"

    def action_post(self):
        self.env["soles.access.operation"]._check("payment")
        return super().action_post()
