# Soles - Control de Accesos por Puesto

Módulo independiente para Odoo 18. No requiere `base_user_role` ni `dynamic_access_profiles`.

## Qué hace

- **Roles por puesto.** Cada rol tiene puestos, permisos y acciones críticas permitidas.
- **Permisos exactos.** El usuario con rol tiene lo de su rol, ni más ni menos. Un cambio a mano se rechaza y uno hecho por otra vía se corrige cada hora.
- **Candados en el servidor.** 12 acciones: validar almacén, desechos, ajustes, facturas de cliente y proveedor, asientos manuales, pagos, compras, costo, crédito, borrar contactos y cuentas bancarias.
- **Control de pantallas por rol.** Botones, acciones del engrane, reportes, imprimir, exportar, importar, archivar, duplicar o el engrane completo.
- **Simulación.** Muestra qué gana, qué pierde y qué usó cada persona antes de aplicar.
- **Respaldo.** Se guarda uno por usuario en cada aplicación y se restaura con un botón.
- **Permisos temporales**, funciones incompatibles, permisos sin uso y bitácora.

Instalarlo no cambia los permisos de nadie: un usuario queda controlado solo cuando se le aplica un rol.

## Puesta en marcha

1. Copiar la carpeta `soles_access` al repositorio de Odoo.sh, en la rama de staging, e instalar.
2. *Accesos Soles › Roles*: revisar los roles y los avisos de "No se encontró en esta base".
3. *Temporales*: agregar los complementos (Precio A, Precio B, Cambio de almacén, Exportar) a quien los necesite. Van sin fechas si son permanentes. Hacerlo **antes** de aplicar el rol.
4. *Usuarios*: marcar una persona de cada puesto y usar **Simular**. Leer los avisos y aplicar.
5. Probar con su sesión: cotizar, confirmar, abrir la entrega e intentar validar.
6. Seguir con el resto del área desde **Simular pendientes**.
7. *Ajustes › Accesos Soles*: limpiar la plantilla de usuario nuevo.
8. Cuando todos los puestos tengan rol, encender la asignación a usuarios nuevos y pasar los candados a "Todos los usuarios internos".

Para crear el rol de otra área: nuevo rol, elegir los puestos y **Proponer permisos según el puesto**. Después hay que recortarlo.

## Ocultar botones, engrane, imprimir, exportar e importar

**En todas las pantallas:** *Roles › (rol) › Pantallas*. Marca lo que el rol puede hacer.

**En una sola pantalla:** ábrela, entra al engrane y elige **Configurar por rol** (solo lo ven los administradores de accesos). Elige el rol y verás todos sus botones, acciones y reportes, también los de Studio.

- *Ocultar*: deja de verse para ese rol. Si varios botones ejecutan lo mismo (Odoo tiene dos "Validar"), se ocultan todos.
- *Bloquear también en el servidor*: además rechaza la llamada por API. Los procesos internos que usan ese método siguen funcionando.
- *Copiar a otros roles*: repite la configuración.

Reglas:

- Los permisos suman. Con dos roles, se ve lo que cualquiera de los dos permita.
- Un complemento nunca oculta. Lo que se marca en él se devuelve a quien lo tenga.
- Solo aplica a usuarios controlados por rol. El usuario debe recargar la página para ver el cambio.
- De inicio ningún rol puede importar. Archivar queda para Gerente comercial y Supervisor de operaciones; exportar, para Gerente comercial y el complemento Exportar.

## Actualizar desde 1.0.0

Reemplazar la carpeta y actualizar el módulo. Se conservan roles, usuarios y respaldos. Los usuarios que ya tenían rol pierden importar y archivar según la lista anterior.

## Límites

- "Sin imprimir" bloquea los reportes PDF de Odoo. No impide enviar el documento por correo ni usar la impresión del navegador.
- Los reportes contables de Enterprise tienen su propia exportación a PDF y Excel, que no pasa por aquí.
- "Insertar en hoja de cálculo" se oculta junto con exportar, pero no se bloquea en el servidor.

- Los candados no cubren código que escriba directamente en la base ni a OdooBot.
- "Cambiar costo", "crédito", "borrar contactos" y "cuentas bancarias" omiten los procesos internos de Odoo que corren con sudo.
- Los precios de proveedor son de lectura para todo usuario interno en Odoo estándar; este módulo no lo cambia.
- No usar en el mismo usuario un perfil de `dynamic_access_profiles`: ambos reescriben los grupos.

## Pruebas

`odoo-bin -d BASE -u soles_access --test-tags /soles_access --stop-after-init`
