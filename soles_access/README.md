# Soles - Control de Accesos por Puesto

Módulo independiente para Odoo 18. Todo se administra desde el rol.

## El rol

*Accesos Soles › Roles*. Cada rol tiene cuatro pestañas:

1. **Pantallas y botones.** Una línea por pantalla:
   - *Acceso*: "Según sus permisos" o **"Solo consulta"** (ve los registros, pero no crea, edita, borra ni usa botones).
   - *Ocultar*: botones, acciones del engrane y reportes que el rol no verá, elegidos por nombre.
   - *Permitir*: botones que sí verá, aunque Odoo los reserve a otro grupo o la pantalla sea de solo consulta.
   - Abajo, los permisos rápidos para todas las pantallas: imprimir, exportar, importar, engrane, archivar y duplicar.
2. **Usuarios.** Agregar varios a la vez; el rol se aplica al guardar.
3. **Módulos y grupos.** Los permisos de Odoo que abren cada aplicación.
4. **Acciones críticas.** Se revisan en el servidor por cualquier vía.

La lista de botones se lee de la pantalla real: incluye los de Studio y los de módulos nuevos, sin tocar código. También se puede configurar desde la propia pantalla: engrane › **Configurar por rol**.

"Solo consulta" da por sí mismo la lectura que la pantalla necesita. No hay que crear grupos.

## Asignar roles

- **Desde el rol:** botón *Asignar usuarios* o pestaña *Usuarios*.
- **Desde la lista de usuarios:** cambiar la columna *Rol*. Con varios marcados, el cambio se aplica a todos.
- **Por puesto:** menú *Asignar por puesto*; cada quien recibe el rol de su puesto.

Se aplica al momento y se guarda un respaldo de cada usuario en *Revisión › Respaldos*.
Los permisos temporales, con fecha y motivo, están en la ficha del usuario.

## Reglas

- Los permisos suman: con dos roles se tiene lo que cualquiera de los dos permita.
- Un complemento (Precio B, Exportar) nunca quita nada; solo agrega.
- Lo oculto también se bloquea si se pide por API. Los procesos internos siguen funcionando: confirmar una venta crea su salida aunque el vendedor no pueda editarla.
- Solo aplica a usuarios con rol. Deben recargar la página para ver un cambio.

## Límites

- "Permitir" muestra el botón, pero no da permisos sobre los datos: si el proceso necesita escribir algo que el rol no puede, Odoo lo rechaza. En ese caso hay que agregar el grupo en *Módulos y grupos*.
- "Sin imprimir" bloquea los PDF de Odoo; no impide enviar por correo ni imprimir desde el navegador.
- Los reportes contables de Enterprise tienen su propia exportación, que no pasa por aquí.
- "Insertar en hoja de cálculo" se oculta junto con exportar, pero no se bloquea en el servidor.
- No usar en el mismo usuario un perfil de `dynamic_access_profiles`: ambos reescriben los grupos.

## Actualizar desde 1.x

Reemplazar la carpeta y actualizar el módulo. Se conservan roles, usuarios, respaldos y botones ocultos. Se agrega a los roles de Ventas el botón "Entrega" y la salida de almacén en solo consulta, y a Almacén el pedido de venta en solo consulta.

## Pruebas

`odoo-bin -d BASE -u soles_access --test-tags /soles_access --stop-after-init`
