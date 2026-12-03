from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SolesApprovalSendWizard(models.TransientModel):
    """Confirmación del vendedor antes de enviar la solicitud de aprobación."""

    _name = "soles.approval.send.wizard"
    _description = "Confirmar envío a aprobación de descuento"

    order_id = fields.Many2one("sale.order", required=True, ondelete="cascade", readonly=True)
    summary = fields.Html(compute="_compute_summary", sanitize=False)
    justification = fields.Text(
        "Justificación", help="Motivo del descuento adicional; lo verán los aprobadores.")

    @api.depends("order_id")
    def _compute_summary(self):
        Request = self.env["soles.approval.request"]
        for wiz in self:
            order = wiz.order_id
            lines = order.order_line.filtered("soles_out_of_range")
            rows = Markup("").join(Markup(
                "<tr><td>%s</td><td>%s</td><td class='text-end'>%s%%</td>"
                "<td class='text-end'>%s%%</td><td class='text-end text-danger'>+%s</td></tr>") % (
                l.product_id.display_name, l.soles_source_label or "",
                f"{l.soles_max_equiv_discount:.2f}", f"{l.soles_equiv_discount:.2f}",
                f"{l.soles_excess:.2f}") for l in lines)
            plan = Request._soles_plan_steps(order)
            def who(p):
                rule = p["rule"]
                if rule and rule.approver_type == "approval_team" and \
                        rule.approval_team_id.distribution != "all":
                    return _("se asignará a una persona de %s (reparto automático)", rule.approval_team_id.name)
                return ", ".join(p["approvers"].mapped("name"))
            steps = Markup("").join(Markup("<li><b>%s</b> · %s: %s%s</li>") % (
                p["name"], p["description"], who(p),
                _(" (todos deben aprobar)") if p["mode"] == "all" else "") for p in plan) \
                or Markup("<li class='text-danger'>%s</li>") % _(
                    "No hay aprobadores disponibles distintos a ti. Pide que configuren la matriz.")
            wiz.summary = Markup(
                "<p>%s</p><table class='table table-sm'><thead><tr><th>%s</th><th>%s</th>"
                "<th class='text-end'>%s</th><th class='text-end'>%s</th><th class='text-end'>%s</th>"
                "</tr></thead><tbody>%s</tbody></table><p>%s</p><ol>%s</ol><p class='text-muted'>%s</p>") % (
                _("Estas líneas superan el descuento permitido:"),
                _("Producto"), _("Origen"), _("Tope"), _("Solicitado"), _("Puntos"), rows,
                _("La solicitud se enviará a:"), steps,
                _("Mientras esté pendiente podrás editar la cotización, pero no enviarla, imprimirla ni confirmarla."))

    def action_send(self):
        self.ensure_one()
        order = self.order_id
        if not order.soles_requires_approval:
            raise UserError(_("La cotización ya no tiene descuentos fuera de rango."))
        order._soles_send_approval_request(self.justification)
        return {"type": "ir.actions.act_window_close"}
