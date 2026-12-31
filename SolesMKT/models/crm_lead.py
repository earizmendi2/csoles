# ==========================================================
# CORPORATIVO GLOBAL SOLES
# MÓDULO: DATOS DE MARKETING
# ARCHIVO: crm_lead.py
# ==========================================================
#
# OBJETIVO:
# Transferir el origen del cliente desde CRM hacia Contactos
# cuando se genere un nuevo cliente desde un lead.
#
# ==========================================================

import logging

from odoo import models

_logger = logging.getLogger(__name__)

class CrmLead(models.Model):
    _inherit = 'crm.lead'

    def _create_customer(self):
        """
        Conserva la creación nativa y copia un origen compatible al contacto.

        Se ejecuta cuando Odoo crea un cliente desde el lead. No actualiza en
        lote contactos existentes ni mantiene sincronizados cambios posteriores.
        Si falta el campo Studio o su opción no es compatible, deja el contacto
        creado y registra una advertencia en el servidor.
        """

        # Garantizar que se procesa un único lead.
        self.ensure_one()

        # Crear primero el contacto con el comportamiento original de Odoo.
        contacto = super()._create_customer()

        # Nombre técnico del campo creado mediante Studio.
        campo_origen = 'x_studio_origen_de_cliente'

        # El campo Studio pertenece a la base del cliente, no lo crea este addon.
        if (
            campo_origen not in self._fields
            or campo_origen not in contacto._fields
        ):
            _logger.warning(
                "Soles MKT: campo de origen ausente en CRM o Contactos."
            )
            return contacto

        # Obtener el origen registrado en el lead.
        origen = self[campo_origen]

        # Finalizar si el lead no tiene origen.
        if not origen:
            return contacto

        # Consultar las opciones disponibles de Contactos.
        informacion_campo = contacto.fields_get(
            [campo_origen],
            attributes = ['selection']
        )

        opciones = informacion_campo.get(
            campo_origen, {}
        ).get('selection',[])

        valores_permitidos = dict(opciones)

        # Comparar los valores técnicos de selección, no las etiquetas visibles.
        if origen in valores_permitidos:

            contacto.write({
                campo_origen: origen,
            })
        else:
            _logger.warning(
                "Soles MKT: origen '%s' incompatible "
                "con el contacto %s.",
                origen,
                contacto.id
            )

        # Devolver el contacto al proceso de Odoo.
        return contacto
