from odoo import api, models

QUANTITY_FIELDS = {
    "quantity", "qty_done", "product_id", "product_uom_id", "location_id", "location_dest_id",
    "lot_id", "lot_name", "package_id", "result_package_id", "owner_id",
}


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def button_validate(self):
        self.env["soles.access.operation"]._check(
            "stock_validate", self.picking_type_id.warehouse_id)
        return super().button_validate()


class StockMoveLine(models.Model):
    _inherit = "stock.move.line"

    # Editar un movimiento ya hecho también cambia las existencias.
    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        done = lines.filtered(lambda line: line.move_id.state == "done")
        if done:
            self.env["soles.access.operation"]._check(
                "stock_validate", done.picking_id.picking_type_id.warehouse_id)
        return lines

    def write(self, vals):
        if QUANTITY_FIELDS & set(vals):
            done = self.filtered(lambda line: line.state == "done")
            if done:
                self.env["soles.access.operation"]._check(
                    "stock_validate", done.picking_id.picking_type_id.warehouse_id)
        return super().write(vals)


class StockScrap(models.Model):
    _inherit = "stock.scrap"

    def do_scrap(self):
        self.env["soles.access.operation"]._check("stock_scrap", self.location_id.warehouse_id)
        return super().do_scrap()


class StockQuant(models.Model):
    _inherit = "stock.quant"

    def _apply_inventory(self, *args, **kwargs):
        self.env["soles.access.operation"]._check("stock_adjust", self.location_id.warehouse_id)
        return super()._apply_inventory(*args, **kwargs)
