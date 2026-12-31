from odoo import api, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    @api.model_create_multi
    def create(self, vals_list):
        employees = super().create(vals_list)
        employees._soles_job_changed()
        return employees

    def write(self, vals):
        res = super().write(vals)
        if {"job_id", "job_title", "user_id"} & set(vals):
            self._soles_job_changed()
        return res

    def _soles_job_changed(self):
        for employee in self.sudo().filtered("user_id"):
            employee.user_id._soles_update_from_job(employee)
