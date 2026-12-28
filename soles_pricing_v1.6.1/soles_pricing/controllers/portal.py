from odoo import http
from odoo.http import request

from odoo.addons.sale.controllers.portal import CustomerPortal


class SolesCustomerPortal(CustomerPortal):

    @http.route()
    def portal_order_page(self, order_id, report_type=None, access_token=None, message=False,
                          download=False, downpayment=None, **kw):
        order = request.env["sale.order"].sudo().browse(order_id).exists()
        if order and order.soles_blocked:
            # Cotización pendiente de aprobación de descuento: no se expone en el portal.
            return request.redirect("/my")
        return super().portal_order_page(order_id, report_type=report_type, access_token=access_token,
                                         message=message, download=download, downpayment=downpayment,
                                         **kw)
