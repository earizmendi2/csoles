from odoo import api, models


class SolesApprovalRule(models.Model):
    _inherit = "soles.approval.rule"

    @api.model
    def _soles_resolve_manager(self, user, levels, company):
        """Sube `levels` niveles por el campo Gerente (parent_id) de la ficha de empleado."""
        if not user:
            return self.env["res.users"]
        Employee = self.env["hr.employee"].sudo().with_context(active_test=False)
        employee = Employee.search([("user_id", "=", user.id), ("company_id", "in", [company.id, False])],
                                   limit=1) or Employee.search([("user_id", "=", user.id)], limit=1)
        seen = set()
        for _i in range(max(levels, 1)):
            if not employee or employee.id in seen:
                return self.env["res.users"]
            seen.add(employee.id)
            employee = employee.parent_id
        return employee.user_id if employee else self.env["res.users"]
