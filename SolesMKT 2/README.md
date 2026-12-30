# Datos de Marketing — Odoo 18

Para entender el código, los cálculos y las opciones de ampliación, consultar
la [guía del módulo](GUIA_DEL_MODULO.md).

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
- Cotizaciones: estado actual **Enviada**. Al confirmarse pasan a órdenes de
  venta; no se conserva un contador histórico de cotizaciones.
- Órdenes: confirmadas. Se excluyen borradores y canceladas.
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

## Validación local sin Odoo

```text
python tools/validate_report_sql.py
```

Este comprobador ejecuta las consultas de resumen y detalle con datos simulados
en SQLite, adaptando los casts de PostgreSQL. Comprueba conciliación, documentos
agrupados, devoluciones, filtros y valores técnicos del XML. No sustituye la instalación ni las pruebas ORM
en Odoo/PostgreSQL.

Si la instalación muestra **No se encontró el modelo** y el contexto del error
incluye espacios o saltos de línea alrededor del nombre, revisar los campos
`model` y `res_model` del XML. Deben contener el nombre exacto, por ejemplo
`<field name="model">soles.marketing.report</field>`. La versión `18.0.1.1.1`
corrige ese formato y los valores de la acción; desplegar los archivos corregidos
y volver a instalar el módulo si la instalación anterior falló.
