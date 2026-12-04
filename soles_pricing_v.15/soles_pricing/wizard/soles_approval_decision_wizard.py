from odoo import _, fields, models
from odoo.exceptions import UserError


class SolesApprovalDecisionWizard(models.TransientModel):
    _name = "soles.approval.decision.wizard"
    _description = "Aprobar / rechazar descuento"

    request_id = fields.Many2one("soles.approval.request", required=True, ondelete="cascade")
    decision = fields.Selection([("approve", "Aprobar"), ("reject", "Rechazar")], required=True,
                                default="approve")
    comment = fields.Text("Comentario")
    line_ids = fields.One2many(related="request_id.line_ids")
    justification = fields.Text(related="request_id.justification", string="Justificación del vendedor")
    requester_id = fields.Many2one(related="request_id.requester_id", string="Vendedor")

    def action_confirm(self):
        self.ensure_one()
        if self.decision == "reject":
            if not self.comment:
                raise UserError(_("Indica el motivo del rechazo."))
            self.request_id.action_reject(self.comment)
        else:
            self.request_id.action_approve(self.comment)
        return {"type": "ir.actions.act_window_close"}
