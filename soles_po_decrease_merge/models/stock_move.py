# -*- coding: utf-8 -*-
from odoo import api, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    @api.model
    def _prepare_merge_negative_moves_excluded_distinct_fields(self):
        """Permite que el movimiento negativo generado al bajar la cantidad de una OC
        se reste del movimiento pendiente aunque su costo unitario sea distinto
        (cambio de tipo de cambio o de precio de la línea)."""
        fields = super()._prepare_merge_negative_moves_excluded_distinct_fields()
        if 'price_unit' not in fields:
            fields = fields + ['price_unit']
        return fields
