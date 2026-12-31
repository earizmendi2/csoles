# Accesos Soles (Odoo 18)

Módulo `soles_access`, versión 18.0.3.2.0. Un rol por persona. No depende de módulos externos.

Usa solo pantallas estándar de Odoo.

## Configurar un rol

*Accesos Soles › Roles*, abre o crea el rol:

1. **Módulos:** agrega el módulo **Con acceso**. Da el módulo completo; la columna *Permiso que da en Odoo* dice cuál.
2. **Menús ocultos:** *Agregar una línea*, busca por módulo o menú y marca varios. Ocultar un menú oculta también lo que tiene adentro: basta con *Configuración*.
3. **Botones bloqueados:** *Agregar una línea*, busca por botón, pantalla o método (`sale.order.action_confirm`) y marca varios. Si no aparece, **Nuevo** permite escribir el objeto y el método.
4. **Pantallas:** solo consulta; quitar crear, editar o borrar; qué registros ve; permisos rápidos de esa pantalla.
5. **Permisos rápidos:** engrane, imprimir, exportar, importar, archivar y duplicar en todas las pantallas.

Bloquear un botón lo quita de la pantalla e impide ejecutar su método, también por API. Los usuarios deben recargar la página.

**Atajo:** en cualquier pantalla, engrane › **Bloquear botones por rol**: eliges el rol y marcas en una lista los botones de esa pantalla.

Para una sola persona: *Excepciones*, con motivo.

## Cómo se decide un permiso

Manda lo más específico: módulo, permiso rápido, pantalla, botón y, sobre todo, la excepción de la persona.

- **Con acceso** da solo ese módulo, no las otras aplicaciones que compartan su menú.
- Los módulos que Odoo solo abre con *Ajustes* no se pueden dar desde un rol.
- **Ocultar un menú** no cierra los datos; para eso se bloquea "Ver" en su pantalla.
- **Solo consulta** deja ver y bloquea los botones de proceso, también los que Odoo agregue después. **Botones permitidos** deja alguno.
- **Basado en:** el rol hereda de otro y solo se configura lo que cambia.
- **Otros permisos de Odoo:** solo para los grupos que usan las automatizaciones (Precio A, B o C).

## Qué registros ve

En cada pantalla del rol: **Todos**, **Los de su equipo** o **Solo los suyos**. Con las dos últimas se elige qué dato dice de quién es el registro:

| Pantalla | Dato |
|---|---|
| Orden de venta | Vendedor |
| Traslado | Orden de venta › Vendedor |
| Factura | Vendedor |

- Manda sobre las reglas de Odoo de "propios" o "todos". La separación por empresa se respeta siempre.
- "Su equipo" son quienes comparten equipo de ventas con la persona.
- Un registro sin ese dato no lo ve quien solo ve los suyos.
- Es por pantalla: quien deba ver todos los pedidos y todas sus salidas necesita las dos.
- Los reportes, como Análisis de ventas, son otra pantalla y se configuran aparte.

## Excepciones

Cambian un permiso a una sola persona, con motivo obligatorio y fecha de fin opcional. Terminan solas. Están todas en el menú *Excepciones*.

## Asignar

- Desde el rol: *Asignar usuarios* o la pestaña *Usuarios*.
- Desde *Usuarios*: marca varios y cambia la columna *Rol*, o usa *Asignar rol*.
- *Usuarios › Asignar por puesto*: a cada quien el rol ligado a su puesto.

Se aplica al momento y se guarda un respaldo de cada usuario en *Historial*. El usuario debe recargar la página.

## Grupos

Muestra qué permite cada grupo, quién lo tiene, dónde se usa y qué otro grupo lo anula. Solo se limpian los personalizados; los de Odoo son de consulta porque al actualizar regresarían. Orden recomendado: pasar usuarios a un rol, quitar accesos y archivar. Cada cambio guarda un respaldo que se puede restaurar.

Solo un administrador del sistema limpia grupos. Un administrador de accesos no puede dar permisos que no tiene.

## Límites

- El bloqueo aplica a lo que la persona pide. Los procesos internos siguen: confirmar una venta crea su salida aunque el vendedor no pueda editarla.
- "Permitir" un botón lo muestra, pero no da permisos sobre los datos que ese proceso cambie.
- "Sin acceso" quita el menú y los permisos del módulo, salvo los que den otros módulos o Odoo a todos.
- Los reportes contables de Enterprise tienen su propia exportación, que no pasa por aquí.
- No asignar a la misma persona un perfil de `dynamic_access_profiles`: ambos reescriben los grupos.

## Actualizar

Desde 3.1: se conserva todo.

Desde 3.0: los módulos que tenían un nivel pasan a **acceso completo**. Revisa sus bloqueos antes de usarlos.

Desde 1.x o 2.0:

Reemplazar la carpeta y actualizar el módulo. Se conservan roles, usuarios asignados, pantallas y botones. Cambia:

- Los complementos desaparecen: quedan archivados como roles y la bitácora avisa quién los tenía, para agregarle una excepción.
- Se quitan la simulación, los candados, las funciones incompatibles y los permisos sin uso.
- El límite por almacén que tenía la ficha del usuario ya no existe.
- Los grupos de lectura que traía el módulo pasan a ser personalizados y se pueden limpiar.

## Pruebas

`odoo-bin -d BASE -u soles_access --test-tags /soles_access --stop-after-init`
