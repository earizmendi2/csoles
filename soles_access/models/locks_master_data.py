from odoo import api, models

# En estos candados se omiten los procesos internos (sudo): Odoo actualiza el costo al
# recibir mercancía y crea cuentas bancarias por su cuenta.


class ProductTemplate(models.Model):
    _inherit = "product.template"

    def write(self, vals):
        if "standard_price" in vals and not self.env.su:
            self.env["soles.access.operation"]._check("product_cost")
        return super().write(vals)


class ProductProduct(models.Model):
    _inherit = "product.product"

    def write(self, vals):
        if "standard_price" in vals and not self.env.su:
            self.env["soles.access.operation"]._check("product_cost")
        return super().write(vals)


class ResPartner(models.Model):
    _inherit = "res.partner"

    def write(self, vals):
        if {"credit_limit", "use_partner_credit_limit"} & set(vals) and not self.env.su:
            self.env["soles.access.operation"]._check("partner_credit")
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_soles_access(self):
        if not self.env.su:
            self.env["soles.access.operation"]._check("partner_delete")


class ResPartnerBank(models.Model):
    _inherit = "res.partner.bank"

    @api.model_create_multi
    def create(self, vals_list):
        if vals_list and not self.env.su:
            self.env["soles.access.operation"]._check("partner_bank")
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            self.env["soles.access.operation"]._check("partner_bank")
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_soles_access(self):
        if not self.env.su:
            self.env["soles.access.operation"]._check("partner_bank")
