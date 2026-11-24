# Soles - Ajuste de recepción al bajar cantidad en OC (Odoo 18)

## Problema
En Odoo 18 estándar, al bajar la cantidad de una OC confirmada con la recepción pendiente,
Odoo crea un movimiento negativo y solo lo resta de la recepción si el costo unitario
(`price_unit`) es idéntico. Si cambió el tipo de cambio (OC en USD) o el precio de la línea
se recalculó desde la lista de precios del proveedor, crea una orden de entrega
Stock -> Proveedores por la diferencia (devolución de algo que nunca se recibió).

Casos: producción P07355–P07366 (TRA80/OUT/01007–01018); staging P07288–P07291.

## Qué hace
Agrega `price_unit` a `_prepare_merge_negative_moves_excluded_distinct_fields()` de
`stock.move`. El movimiento negativo se resta de la recepción pendiente aunque el costo
difiera. Ningún otro comportamiento cambia.

## Validación (Odoo 18.0 Community limpio, 24-nov-2026)
- Sin módulo: bajar 720 -> 594 con cambio de TC crea salida a proveedor por 126 (reproduce el problema).
- Con módulo: la recepción baja a 594, sin salida.
- Valuación al recibir (costo promedio): 594 x precio OC x TC del día de la recepción; no cambia con el módulo.
- Pruebas propias: `tests/test_po_decrease.py` (4 escenarios).
- Pruebas oficiales de `purchase_stock` con el módulo instalado: 212 pruebas, 0 fallas, 0 errores.

## Instalación (Odoo.sh)
1. Copiar la carpeta `soles_po_decrease_merge` al repositorio de addons del proyecto.
2. Hacer push a la rama de **staging**; Odoo.sh reconstruye la base.
3. Aplicaciones > Actualizar lista > instalar "Soles - Ajuste de recepción al bajar cantidad en OC".
4. Probar en staging: OC en USD por 720, confirmar, cambiar el TC del día, bajar a 594 -> no debe aparecer salida.
5. Correr pruebas: `odoo-bin --test-tags /soles_po_decrease_merge`.
6. Merge a producción.

## Desinstalar
Desinstalar el módulo regresa al comportamiento estándar. No crea campos ni datos.

## Al migrar a Odoo 19
Revisar que `stock.move._prepare_merge_negative_moves_excluded_distinct_fields` siga existiendo.
