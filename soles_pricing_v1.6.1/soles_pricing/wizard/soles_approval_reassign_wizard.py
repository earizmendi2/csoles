from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SolesApprovalReassignWizard(models.TransientModel):
    _name = "soles.approval.reassign.wizard"
    _description = "Reasignar aprobación de descuento"

    request_id = fields.Many2one("soles.approval.request", required=True, ondelete="cascade")
    current_approver_ids = fields.Many2many(related="request_id.current_approver_ids", string="Asignado a")
    team_id = fields.Many2one(related="request_id.current_step_id.approval_team_id", string="Equipo")
    allowed_user_ids = fields.Many2many("res.users", compute="_compute_allowed_user_ids")
    user_ids = fields.Many2many("res.users", string="Nuevo(s) aprobador(es)", required=True,
                                domain="[('id', 'in', allowed_user_ids)]")
    reason = fields.Char("Motivo", required=True)

    @api.depends("request_id")
    def _compute_allowed_user_ids(self):
        for wiz in self:
            req = wiz.request_id
            excluded = req._soles_excluded_users_for_request()
            if wiz.team_id:
                users = wiz.team_id._soles_available_users(excluded).user_id
            else:
                users = self.env["res.users"].search([("share", "=", False)]) - excluded
            wiz.allowed_user_ids = users

    def action_reassign(self):
        self.ensure_one()
        if not self.request_id.can_reassign:
            raise UserError(_("Solo el líder del equipo o un administrador puede reasignar."))
        self.request_id.sudo()._soles_reassign(self.user_ids, self.reason)
        return {"type": "ir.actions.act_window_close"}
