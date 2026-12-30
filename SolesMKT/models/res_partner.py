# ==========================================================
# CORPORATIVO GLOBAL SOLES
# MÓDULO: DATOS DE MARKETING
# ARCHIVO: res_partner.py
# ==========================================================
#
# OBJETIVO:
# Centralizar los criterios de identificación de contactos
# provenientes de Marketing.
#
# ==========================================================

from odoo import api, models

class ResPartner(models.Model):
    _inherit = 'res.partner'

    # ======================================================
    # DOMINIO DE CONTACTOS DE MARKETING
    # ======================================================

    @api.model
    def _get_soles_mkt_domain(self):
        """
        Devuelve el filtro de origen utilizado por las consultas del reporte.

        MKT debe ser el valor técnico de la selección Studio. La consulta SQL
        también contiene ese criterio: si cambia, revisar ambos lugares.
        Este método solo devuelve condiciones; no busca ni modifica contactos.
        """

        return [
            ('x_studio_origen_de_cliente','=','MKT'),
        ]


