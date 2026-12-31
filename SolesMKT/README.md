# Datos de Marketing — Odoo 18

Para entender el código, los cálculos y las opciones de ampliación, consultar
la [guía del módulo](GUIA_DEL_MODULO.md).

La entrega actual consolidada es **18.0.1.2.3**.
Consultar sus cambios y el alcance de la validación en [CHANGELOG.md](CHANGELOG.md).

En **Contactos → Datos de Marketing** se muestra una fila por contacto activo
con `x_studio_origen_de_cliente = 'MKT'`, incluido si todavía no tiene documentos.
El vendedor es el asignado actualmente al contacto.

Al seleccionar un cliente se abre su resumen y cuatro pestañas: cotizaciones,
órdenes de venta, facturas y notas de crédito. Los botones **Abrir** permiten
consultar los documentos originales con los permisos del usuario.

## Criterios del reporte

- Se consulta la compañía actual, no se suman varias compañías.
- Solo se incluyen documentos en USD, con impuestos incluidos. No hay conversión
  de otras monedas.
- Cotizaciones en borrador (`draft`) y enviadas (`sent`), sin límite de fecha.
- Al confirmar, el mismo documento pasa a orden de venta (`sale`) y deja de
  sumar como cotización. Los documentos cancelados quedan fuera de ambos totales.
- Facturas y NC: publicadas y vinculadas a órdenes completamente facturadas.
  Si una devolución cambia el estado de facturación, también se comprueban las
  cantidades originalmente facturadas en la misma unidad de medida.
- Las facturas agrupadas se distribuyen por el peso de las líneas relacionadas;
  una línea compartida entre órdenes se reparte entre ellas. Una NC sin líneas
  relacionadas usa la distribución de su factura original. Estos importes se
  redondean a dos decimales por documento y contacto.
- Facturación neta = facturación original − notas de crédito. Las NC sin factura
  de reversión identificada cuentan en el resumen, pero no se imputan a una
  factura individual por una relación inferida.
- Los documentos se asignan al contacto exacto de la orden, sin consolidar la
  empresa matriz y sus contactos hijos.
- Se respetan los permisos de lectura y reglas de los modelos de contactos,
  ventas y facturas. Sin acceso al modelo de ventas o facturas, sus cifras son
  cero. El grupo del reporte no concede acceso adicional a esos documentos.

## Dependencias

Este repositorio es un addon para un servidor **Odoo 18**. No tiene dependencias
Python externas adicionales ni necesita un `pip install` propio. El comprobador
local de SQL utiliza exclusivamente la biblioteca estándar de Python.

Las aplicaciones requeridas están declaradas en `__manifest__.py`: `base`,
`contacts`, `crm`, `sale_management` y `account`. Odoo resuelve estas dependencias
al instalar el addon en el servidor. Los campos Studio indicados abajo deben
existir previamente en esa base de datos.

Las dependencias Python y de sistema del servidor Odoo se administran con la
instalación de Odoo, fuera de este addon; copiar este módulo no instala el servidor
ni PostgreSQL. No se incluye un paquete `odoo` de PyPI como sustituto del servidor.

El `.gitignore` excluye entornos virtuales, cachés, registros, datos locales de
Odoo, copias de seguridad, archivos `.env` y configuración local `odoo.conf`.
Las plantillas `.env.example` pueden versionarse sin credenciales reales.

## Pruebas locales en Windows

En el equipo de desarrollo ya configurado, abrir `%LOCALAPPDATA%\SolesMKT-Odoo18`
desde el Explorador. [Guía de uso, datos de prueba y diagnóstico](ODOO_LOCAL.md).
El entorno carga el código de la carpeta de trabajo mediante un enlace de directorio.
Después de guardar cambios en Python, XML o permisos, ejecutar **Actualizar.cmd**.
Para validar el módulo con el ORM y PostgreSQL, ejecutar **Pruebas.cmd**.
Estas operaciones usan la base local `soles_local` y no requieren subir cambios a Git.

## Instalación y actualización

1. Colocar esta carpeta con el nombre técnico **SolesMKT** en el directorio de
   addons de Odoo 18. Los identificadores XML y CSV usan ese nombre.
2. Comprobar que el campo Studio `x_studio_origen_de_cliente` existe en Contactos
   como selección almacenada con valor técnico `MKT`. Para transferir el origen
   desde CRM, debe existir en ambos modelos con opciones compatibles.
3. Reiniciar Odoo, actualizar la lista de aplicaciones e instalar **Datos de
   Marketing**. Si ya está instalado, actualizar el módulo.
4. Asignar **Marketing Soles / Consultar datos de Marketing** a los usuarios y
   comprobar sus permisos habituales sobre ventas y facturación.

En staging, con la configuración y rutas de addons propias del servidor:

```text
odoo-bin -c odoo.conf -d BASE_STAGING -u SolesMKT --stop-after-init
odoo-bin -c odoo.conf -d BASE_PRUEBAS -i SolesMKT --test-enable --test-tags /SolesMKT --stop-after-init
```

La base de pruebas debe contener los campos Studio y configuración contable
necesarios para crear y publicar facturas. No ejecutar las pruebas en producción.

Para volver a desplegar después de reiniciar staging, subir la carpeta completa
de esta versión y actualizar **Datos de Marketing** antes de abrir el reporte.
Reiniciar el servicio por sí solo no incorpora los archivos locales. Comprobar
que la versión instalada sea `18.0.1.2.3`; en Shell de Odoo.sh puede consultarse
sin modificar datos:

```bash
psql -X -c "SELECT name, state, latest_version AS version_instalada FROM ir_module_module WHERE name='SolesMKT';"
```

La versión guardada en la base no comprueba por sí sola qué archivos se copiaron.
Después de completar el despliegue y reinicio, verificar también los archivos:

```bash
python3 /home/odoo/src/user/SolesMKT/tools/verify_deployment.py
```

Debe mostrar `18.0.1.2.3` y que los diez archivos funcionales coinciden con la
entrega. Solo lee archivos: no consulta la base ni ejecuta el reporte. Si detecta
diferencias, completar la copia de la entrega antes de volver a probar el listado.
La comprobación se refiere a disco; no inspecciona workers que ya estaban iniciados.

Edita siempre la carpeta base del repositorio. Para enviar el módulo, regenera
`dist/SolesMKT.zip` desde esa carpeta. El comando actualiza el mismo archivo.
Evita comprimir el directorio completo desde el Explorador, ya que incluiría
el historial de Git, el entorno local y entregas antiguas.

```text
python tools/validate_report_sql.py
python tools/build_release.py
python tools/verify_deployment.py
```

El ZIP incluye una única carpeta raíz `SolesMKT/`. Excluye
Git, credenciales, entornos virtuales y cachés. `RELEASE.json` debe acompañar a los
archivos de la misma entrega.

## Validación local sin Odoo

```text
python tools/validate_report_sql.py
```

Este comprobador ejecuta las consultas de resumen y detalle con datos simulados
en SQLite, adaptando los casts de PostgreSQL. Comprueba conciliación, documentos
agrupados, devoluciones, filtros y valores técnicos del XML. No sustituye la instalación ni las pruebas ORM
en Odoo/PostgreSQL.

### Si el reporte tarda al abrirse

Para observar un pico desde la Shell de staging, comprobar que la ruta apunta
a la copia del módulo y ejecutar lo siguiente antes de abrir el listado una vez.

```bash
SOLES_MKT_WATCH=1 odoo-bin shell --no-http < /home/odoo/src/user/SolesMKT/tools/profile_marketing_report.py
```

Durante 30 muestras, el monitor imprime la hora UTC, consultas visibles activas,
duración, esperas y PID bloqueadores. No ejecuta el reporte, no imprime el SQL
ni cancela operaciones. Compara las horas con el gráfico y el registro de
`soles.marketing.report/web_search_read`. Si el mismo PID muestra duración
creciente, revisa la espera. Una espera `Lock` con bloqueadores indica contención.
Una espera vacía por sí sola no prueba saturación de CPU. La detección por texto
puede omitir consultas cortas, truncadas o de usuarios sin visibilidad.


La versión `18.0.1.2.3` requiere PostgreSQL 12 o posterior por el uso de
`MATERIALIZED` y `NOT MATERIALIZED`. La selección de la página se hace antes
del reparto contable al ordenar y filtrar por datos del contacto. Los filtros
por totales, agrupaciones y exportaciones completas pueden necesitar más trabajo.
Actualizar el módulo en staging y comprobar dos páginas, el detalle de un cliente,
una factura compartida, sus devoluciones y el acceso de usuarios restringidos.

Si la espera continúa, capturar `odoo.log` del instante de apertura del reporte,
especialmente las entradas de `soles.marketing.report`, `web_search_read`,
consultas lentas o límites de tiempo. Confirmar también si las demás pantallas
responden. Eso permite distinguir una consulta costosa de un bloqueo o problema
del servidor. Las pruebas locales no garantizan el rendimiento en Odoo.sh.

Si `pg_stat_activity` muestra una consulta del reporte activa durante minutos,
obtener su plan antes de cambiar de nuevo los cálculos. El auxiliar
`tools/profile_marketing_report.py` reconstruye el listado con las reglas de un
usuario y por defecto solicita `EXPLAIN (ANALYZE FALSE)`: no ejecuta el SELECT del reporte.
Usa un cursor de solo lectura, un límite de 15 segundos por sentencia y uno de
3 segundos para esperas por bloqueos. Imprime también la versión instalada.

En Shell de la rama de staging, con el archivo disponible en esa ruta:

```bash
odoo-bin shell --no-http < /home/odoo/src/user/SolesMKT/tools/profile_marketing_report.py
```

Sin UID el auxiliar muestra los usuarios del grupo y termina. Repetir añadiendo
`SOLES_MKT_PROFILE_UID=ID_USUARIO` antes de `odoo-bin`, sustituyendo `ID_USUARIO`
por el ID del usuario que abrió el reporte. Si ese usuario no tiene acceso,
el diagnóstico informa del caso sin generar el plan ni cambiar permisos.
Si se seleccionó otra compañía en
la interfaz, añadir `SOLES_MKT_PROFILE_COMPANY_ID=ID` antes de `odoo-bin`. El
diagnóstico imprime la compañía utilizada. No cancela las consultas ya activas
y no reproduce filtros o agrupaciones adicionales de la pantalla. Requiere
Odoo/PostgreSQL; no se ha ejecutado contra el servidor desde este equipo.

Para medir el tiempo real en staging, añadir `SOLES_MKT_ANALYZE=1` junto al UID.
Esta opción **ejecuta** el SELECT con `EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)`.
Comparar `Execution Time`, filas y bloques leídos con el mismo usuario, compañía
y datos. Mantiene el límite de 15 segundos y la transacción de solo lectura.

### Errores de instalación

Si la instalación muestra **No se encontró el modelo** y el contexto del error
incluye espacios o saltos de línea alrededor del nombre, revisar los campos
`model` y `res_model` del XML. Deben contener el nombre exacto, por ejemplo
`<field name="model">soles.marketing.report</field>`. La versión `18.0.1.1.1`
corrige ese formato y los valores de la acción; desplegar los archivos corregidos
y volver a instalar el módulo si la instalación anterior falló.
