from odoo import _, models
from odoo.exceptions import UserError


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        report = self._get_report(report_ref)
        if report.model == "sale.order" and res_ids:
            ids = [res_ids] if isinstance(res_ids, int) else res_ids
            orders = self.env["sale.order"].browse(ids).exists()
            blocked = orders.filtered("soles_blocked")
            if blocked:
                raise UserError(_(
                    "No puedes imprimir %s: tiene descuentos fuera de rango pendientes de aprobación.",
                    ", ".join(blocked.mapped("name"))))
        return super()._render_qweb_pdf(report_ref, res_ids=res_ids, data=data)
