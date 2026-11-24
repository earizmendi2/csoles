# -*- coding: utf-8 -*-
{
    'name': 'Soles - Ajuste de recepción al bajar cantidad en OC',
    'version': '18.0.1.0.0',
    'summary': 'Al bajar la cantidad de una OC confirmada, ajusta la recepción pendiente '
               'aunque el costo unitario haya cambiado (tipo de cambio o precio de lista), '
               'en lugar de crear una devolución al proveedor.',
    'description': """
Problema (Odoo 18 estándar)
---------------------------
Al bajar la cantidad de una línea de una OC confirmada con la recepción pendiente,
Odoo crea un movimiento negativo y trata de restarlo del movimiento pendiente.
Solo lo resta si ambos tienen exactamente el mismo costo unitario (price_unit).
Si el costo cambió (por tipo de cambio en OC en moneda extranjera, o porque el
precio de la línea se recalculó con la lista de precios del proveedor), el movimiento
negativo se convierte en una orden de entrega Stock -> Proveedores (devolución
de mercancía que nunca se recibió).

Solución
--------
Excluye price_unit de los campos que deben coincidir para fusionar movimientos
negativos. La recepción pendiente simplemente baja su cantidad.
No cambia la valuación: al validar la recepción, el costo se toma de la OC.
""",
    'author': 'Corporativo Global Soles de Energía Renovable',
    'license': 'LGPL-3',
    'category': 'Inventory/Purchase',
    'depends': ['purchase_stock'],
    'data': [],
    'installable': True,
    'application': False,
}
