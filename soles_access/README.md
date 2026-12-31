# Accesos Soles (Odoo 18)

Módulo `soles_access`, versión 18.0.3.0.0. Un rol por persona. No depende de módulos externos.

## Cómo se decide un permiso

Cada permiso se marca **Permitir** o **Quitar**; lo que no se elige queda según el rol base. Manda lo más específico:

1. Módulo
2. Permiso rápido (engrane, imprimir, exportar, importar, archivar, duplicar)
3. Pantalla
4. Botón, acción o reporte
5. Excepción de la persona

Las listas de módulos, pantallas y botones se leen de Odoo, incluidos los de Studio.

## Roles

- **Basado en:** el rol hereda todo de otro y solo se configura lo que cambia. "Ventas Precio B" se basa en "Ventas".
- **Módulos:** se elige el módulo y su nivel. Se propone el nivel más bajo que lo abre. "Quitar" lo saca del menú.
- **Pantallas:** ver, crear, editar, borrar, permisos rápidos y botones. "Solo consulta" deja ver y nada más.
- **Permisos de Odoo:** solo para grupos que usan las automatizaciones (Precio A, B o C).

También se configura desde cualquier pantalla: engrane › **Configurar por rol**.

## Qué registros ve

En cada pantalla del rol: **Todos**, **Los de su equipo** o **Solo los suyos**. Con las dos últimas se elige qué dato dice de quién es el registro:

| Pantalla | Dato |
|---|---|
| Orden de venta | Vendedor |
| Traslado | Orden de venta › Vendedor |
| Factura | Vendedor |

- Manda sobre el nivel del módulo (propios o todos). La separación por empresa se respeta siempre.
- "Su equipo" son quienes comparten equipo de ventas con la persona.
- Un registro sin ese dato no lo ve quien solo ve los suyos.
- Es por pantalla: quien deba ver todos los pedidos y todas sus salidas necesita las dos.
- Los reportes, como Análisis de ventas, son otra pantalla y se configuran aparte.

## Excepciones

Cambian un permiso a una sola persona, con motivo obligatorio y fecha de fin opcional. Terminan solas. Están todas en el menú *Excepciones* y en la ficha del usuario.

## Asignar

- Desde el rol: *Asignar usuarios* o la pestaña *Usuarios*.
- Desde *Usuarios*: marcar varios y cambiar la columna *Rol*.
- *Usuarios › Asignar por puesto*: a cada quien el rol de su puesto.

Se aplica al momento y se guarda un respaldo de cada usuario en *Historial*. El usuario debe recargar la página.

## Grupos

Muestra qué permite cada grupo, quién lo tiene, dónde se usa y qué otro grupo lo anula. Solo se limpian los personalizados; los de Odoo son de consulta porque al actualizar regresarían. Orden recomendado: pasar usuarios a un rol, quitar accesos y archivar. Cada cambio guarda un respaldo que se puede restaurar.

Solo un administrador del sistema limpia grupos. Un administrador de accesos no puede dar permisos que no tiene.

## Límites

- "Quitar" un botón también lo bloquea por API. Los procesos internos siguen: confirmar una venta crea su salida aunque el vendedor no pueda editarla.
- "Permitir" un botón lo muestra, pero no da permisos sobre los datos que ese proceso cambie.
- Quitar un módulo lo saca del menú; los datos se cierran en sus pantallas.
- Los reportes contables de Enterprise tienen su propia exportación, que no pasa por aquí.
- No asignar a la misma persona un perfil de `dynamic_access_profiles`: ambos reescriben los grupos.

## Actualizar desde 1.x o 2.0

Reemplazar la carpeta y actualizar el módulo. Se conservan roles, usuarios asignados, pantallas y botones. Cambia:

- Los complementos desaparecen: quedan archivados como roles y la bitácora avisa quién los tenía, para agregarle una excepción.
- Se quitan la simulación, los candados, las funciones incompatibles y los permisos sin uso.
- El límite por almacén que tenía la ficha del usuario ya no existe.
- Los grupos de lectura que traía el módulo pasan a ser personalizados y se pueden limpiar.

## Pruebas

`odoo-bin -d BASE -u soles_access --test-tags /soles_access --stop-after-init`
