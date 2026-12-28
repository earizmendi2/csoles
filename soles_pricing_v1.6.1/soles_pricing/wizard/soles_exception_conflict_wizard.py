from odoo import _, api, fields, models


class SolesExceptionConflictWizard(models.TransientModel):
    _name = "soles.exception.conflict.wizard"
    _description = "Resolver conflicto entre excepciones"

    exception_id = fields.Many2one("soles.partner.exception", string="Nueva excepción", required=True,
                                   ondelete="cascade")
    line_ids = fields.One2many("soles.exception.conflict.wizard.line", "wizard_id", string="Conflictos")
    message = fields.Html(compute="_compute_message")

    @api.depends("exception_id", "line_ids")
    def _compute_message(self):
        for wiz in self:
            wiz.message = _(
                "<p>La excepción <b>%(new)s</b> cubre SKUs que ya tienen otra excepción activa "
                "para este cliente. Elige cuál debe ganar en cada caso. La excepción que pierde "
                "se archiva (o se excluyen esos SKUs) y queda en el historial.</p>",
                new=wiz.exception_id.display_name)

    def action_apply(self):
        self.ensure_one()
        resolutions = {line.existing_exception_id.id: line.winner for line in self.line_ids}
        self.exception_id._soles_do_activate(resolutions)
        return {"type": "ir.actions.act_window_close"}

    def action_all_new(self):
        self.line_ids.write({"winner": "new"})
        return self.action_apply()


class SolesExceptionConflictWizardLine(models.TransientModel):
    _name = "soles.exception.conflict.wizard.line"
    _description = "Conflicto de excepción"

    wizard_id = fields.Many2one("soles.exception.conflict.wizard", required=True, ondelete="cascade")
    existing_exception_id = fields.Many2one("soles.partner.exception", string="Excepción existente",
                                            readonly=True)
    existing_date = fields.Datetime(related="existing_exception_id.date_assigned",
                                    string="Asignada el")
    product_ids = fields.Many2many("product.product", string="SKUs en conflicto", readonly=True)
    product_count = fields.Integer(compute="_compute_product_count", string="# SKUs")
    winner = fields.Selection([
        ("new", "Gana la nueva"),
        ("existing", "Gana la existente"),
    ], required=True, default="new", string="¿Cuál gana?")

    @api.depends("product_ids")
    def _compute_product_count(self):
        for line in self:
            line.product_count = len(line.product_ids)
