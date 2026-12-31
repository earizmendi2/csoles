# Guía del módulo Datos de Marketing

Esta guía explica qué hace **SolesMKT**, cómo está construido y dónde intervenir
para ampliarlo. Los pasos de instalación están en [README.md](README.md).

## 1. Qué problema resuelve

Permite consultar la actividad comercial de los contactos cuyo origen es
Marketing, sin recorrer manualmente sus cotizaciones, ventas y facturas.

En **Contactos → Datos de Marketing** aparece una fila por contacto con su
vendedor actual, cantidades e importes. Al abrirla se muestra el resumen del
cliente y cuatro pestañas de documentos. Cada documento tiene un botón **Abrir**.
El reporte permite consultar información; no crea ventas ni modifica facturas.

Por ejemplo, un cliente puede tener dos cotizaciones enviadas por USD 1,500,
una orden confirmada por USD 1,000, una factura publicada por USD 1,000 y una
nota de crédito por USD 200. Su facturación neta es **USD 800**. Los importes
incluyen los impuestos registrados en los documentos.

## 2. Qué incluye y qué excluye

| Elemento | Criterio actual |
|---|---|
| Contactos | Activos, visibles para el usuario y con origen técnico `MKT`. Incluye los que no tienen documentos. |
| Vendedor del resumen | El asignado actualmente al contacto. |
| Compañía | La compañía actual de Odoo. Los contactos pueden ser de esa compañía o compartidos. |
| Moneda | Solo documentos en USD. No convierte documentos de otras monedas. |
| Cotizaciones | Borrador (`draft`) y enviada (`sent`). Se excluyen las canceladas. |
| Órdenes de venta | Estado `sale` — Confirmada. |
| Facturas y notas de crédito (NC) | De cliente, publicadas, vinculadas a las órdenes admitidas para facturación. No exige que estén pagadas. |
| Antigüedad | Sin filtro de fechas; consulta los registros actuales disponibles. |
| Contacto asociado | El contacto exacto de la orden. No agrupa automáticamente empresas y contactos hijos. |

Odoo conserva el mismo registro de `sale.order` al confirmar. El menú general
puede seguir mostrándolo, pero el filtro nativo de cotizaciones solo incluye
`draft` y `sent`. El reporte sigue ese filtro en el contador, el importe, la pestaña
y el botón. Al pasar a `sale`, el documento cuenta únicamente como orden de venta.
Se incluyen todas las fechas según el estado actual, sin reconstruir estados anteriores.

Por ejemplo, un borrador de 150 USD y una cotización enviada de 300 USD suman
dos cotizaciones por 450 USD. Tras confirmar la segunda, quedan una cotización
por 150 USD y una orden de venta por 300 USD.

Para facturación se admiten órdenes con `invoice_status = 'invoiced'`. También
se comprueba si sus cantidades positivas de producto, excluyendo anticipos, ya
están cubiertas por facturas originales publicadas en la misma unidad de medida.
Esta segunda comprobación permite conservar importes cuando una devolución
cambia el estado de facturación. No reconstruye el historial de la orden y
requiere validación con las unidades de medida y operaciones reales del servidor.

Las facturas manuales sin relación con líneas de venta quedan fuera. Una NC
necesita enlaces a las órdenes o una factura de reversión identificada que tenga
esos enlaces; no se asigna únicamente por coincidir el nombre del cliente.

## 3. Cómo leer las cifras

| Campo técnico | Significado |
|---|---|
| `quotation_count` / `quotation_amount` | Cantidad y total de cotizaciones en borrador y enviadas. |
| `sale_count` / `sale_amount` | Cantidad y total de órdenes confirmadas. |
| `invoice_count` / `invoiced_amount` | Cantidad de facturas incluidas e importe original asignado al contacto. |
| `credit_note_count` / `credit_note_amount` | Cantidad de NC incluidas e importe asignado al contacto. |
| `net_invoiced_amount` | Facturación original menos notas de crédito. No equivale a dinero cobrado. |

Una factura cuenta una vez por contacto aunque cubra varias órdenes de ese
contacto. Si una factura se reparte entre contactos, puede contar en cada uno;
sumar sus contadores no produce necesariamente el número de documentos únicos
de toda la empresa.

### Facturas agrupadas y devoluciones

Una factura puede cubrir varias órdenes. El código toma el importe absoluto
con impuestos de las líneas vinculadas como peso para repartir el total del
documento. Si una línea enlaza varias órdenes, divide su peso entre ellas; si
todos los pesos son cero, reparte por igual entre las órdenes relacionadas.

Ejemplo: una factura de USD 1,000 tiene pesos de USD 600 y USD 400 para dos
órdenes. Se asigna 60 % a la primera y 40 % a la segunda. Solo la parte vinculada
a órdenes admitidas aparece finalmente en el reporte.

Las NC usan primero sus propios enlaces a ventas. Si no los tienen, heredan el
reparto de su factura original mediante `reversed_entry_id`. Este reparto es una
regla proporcional: no garantiza identificar el producto devuelto cuando faltan
enlaces directos. El importe se redondea a dos decimales por documento y contacto.

En la pestaña Facturas, **NC vinculadas** y **Neto** descuentan únicamente las NC
con `reversed_entry_id` hacia esa factura. Una NC enlazada solo a ventas sí puede
reducir el resumen del cliente, sin reducir el neto de una factura individual.

## 4. Mapa de archivos

| Archivo | Para qué sirve |
|---|---|
| `__manifest__.py` | Declara la versión, aplicaciones necesarias y orden de carga de seguridad y vistas. |
| `__init__.py` y `models/__init__.py` | Importan el código que Odoo debe registrar. |
| `models/crm_lead.py` | Copia un origen compatible al contacto que Odoo crea desde un lead. |
| `models/res_partner.py` | Define el filtro de contactos de Marketing. |
| `models/marketing_report.py` | Declara resumen y detalle, construye las consultas y abre documentos. |
| `views/marketing_report_views.xml` | Define listado, búsqueda, formulario, pestañas y botones. |
| `views/marketing_menu.xml` | Añade el acceso dentro de Contactos. |
| `security/marketing_security.xml` | Crea el grupo de consulta y la regla de compañías del resumen. |
| `security/ir.model.access.csv` | Concede lectura de resumen y detalle al grupo, sin crear, editar ni eliminar. |
| `tests/test_marketing_report.py` | Pruebas de integración que necesitan Odoo y una base preparada. |
| `tools/validate_report_sql.py` | Comprobación local con datos simulados, sin instalar Odoo. |
| `tools/build_release.py` / `tools/verify_deployment.py` | Genera el ZIP y comprueba que los archivos desplegados coincidan con la entrega. |
| `tools/profile_marketing_report.py` | Obtiene el plan estimado en Odoo/PostgreSQL sin ejecutar el cálculo del reporte. |

La entrega consolidada actual es `18.0.1.2.3`. `RELEASE.json` registra huellas de
los archivos funcionales; permite detectar una copia incompleta aunque el
manifiesto indique una versión nueva. Los pasos están en el README.

## 5. Cómo funciona el código

### Integración con CRM

`CrmLead` amplía el modelo nativo `crm.lead`. Su método `_create_customer()` llama
primero al comportamiento original con `super()`. Después comprueba el campo
Studio `x_studio_origen_de_cliente` en el lead y el contacto creado.

Si el lead tiene un valor admitido por la selección de Contactos, lo copia. Si
falta el campo o el valor es incompatible, deja el contacto creado y registra
una advertencia. Esta integración no actualiza contactos existentes en lote ni
sincroniza automáticamente cambios posteriores de origen.

### Resumen y detalle

`soles.marketing.report` representa el resumen por contacto.
`soles.marketing.document` representa las filas de las cuatro pestañas.
Ambos utilizan `_auto = False` y `_table_query`: sus filas proceden de consultas
SQL, sin guardar una segunda copia del resultado en una tabla del módulo.

El listado usa `_search()` para seleccionar la página con el ORM cuando los
filtros, reglas y orden solo dependen del contacto. El desplazamiento se aplica
una sola vez y el ID desempata nombres repetidos. El conteo simple usa
`_contact_query()`. Para filtros u orden por importes se calcula antes de paginar.

Las búsquedas por cliente restringen el conjunto de contactos desde el inicio.
Las de cotizaciones y ventas usan `_order_ctes()` y `_order_rows()`. Los IDs
positivos del detalle permiten recuperar el contacto por la inversa de la fórmula
triangular. Las consultas de facturación y resumen comparten `_document_ctes()`.
Los conjuntos materializados solo duran una sentencia y requieren PostgreSQL 12+.
Una **CTE** es una consulta intermedia con
nombre dentro de un bloque SQL `WITH`; permite dividir el cálculo en etapas:

| Etapa | Bloques principales | Resultado |
|---|---|---|
| Seleccionar | `report_parameters`, `marketing_contacts`, `commercial_orders`, `posted_moves` | Compañía, moneda, contactos y documentos candidatos. |
| Delimitar el cálculo | `linked_lines`, `linked_move_ids`, `relevant_posted_moves` | Líneas de órdenes MKT visibles, sus documentos y las NC que revierten esas facturas. |
| Resumir ventas | `order_summary` | Cantidades e importes comerciales por contacto. |
| Admitir facturación | `original_line_quantities`, `invoiced_orders` | Cantidades originales agrupadas por línea y unidad, y órdenes que cumplen el criterio. |
| Relacionar líneas | `invoice_order_links`, `invoice_line_weights`, `invoice_order_weights` | Peso de cada orden en un documento. |
| Repartir | `direct_allocations`, `reversed_allocations`, `all_allocations` | Proporciones directas o heredadas de la factura original. |
| Calcular | `amounts` | Un importe por documento y contacto. |

La consulta del resumen agrupa `amounts` y une sus resultados con los contactos.
`LEFT JOIN` conserva clientes sin documentos y `COALESCE` muestra ceros en lugar
de valores vacíos. La consulta del detalle reutiliza los mismos importes.

Desde la versión `18.0.1.1.2`, las órdenes se filtran por contactos MKT antes
de resumirlas y la cobertura de facturación se calcula por grupos, evitando
repetir una suma por cada línea de venta. El reparto se limita a documentos
relacionados con esas órdenes, pero conserva todas las órdenes de cada documento
seleccionado para respetar la proporción de clientes ajenos a Marketing.

Para la página y el conteo, el ORM selecciona directamente las columnas del
contacto visible. Para calcular importes, `linked_lines` conserva también las
líneas sin factura mediante uniones externas. Las órdenes ya facturadas entran
directamente. Solo las demás necesitan sumar las cantidades originales por
línea en su misma unidad y comprobar si queda alguna cantidad pendiente.
Ambos grupos se combinan con `UNION ALL` sin volver a cruzar todas las líneas
con los totales calculados.

Al comprobar la cobertura original después de una devolución, el filtro
`is_downpayment IS NOT TRUE` acepta líneas con valor falso o nulo. Odoo puede
almacenar un nulo para una línea normal. Excluirlo ocultaría la factura y su
nota de crédito si la orden vuelve al estado pendiente de facturación.

### Qué cambia con 12,000 contactos

El total de Contactos incluye registros que pueden quedar fuera del reporte por
origen, estado, compañía o permisos. Con 12,000 contactos MKT visibles y páginas
de 80 hay 150 páginas. En la apertura normal, `_search()` selecciona los IDs de
la página con el ORM y aplica el desplazamiento una sola vez. PostgreSQL aún puede
examinar u ordenar miles de contactos para obtener esos IDs. El reparto contable
se limita a documentos relevantes para la página y conserva las proporciones de
órdenes de otros clientes en facturas compartidas.

| Operación | Ruta de código | Qué comprobar |
|---|---|---|
| Conteo por datos de contacto | `search_count()` y `_contact_query()` | No necesita tablas contables. |
| Página por cliente | `_can_page_contacts()`, `_search()`, `_contact_ctes()` | El ID desempata nombres iguales. |
| Detalle de ventas o cotizaciones | `SolesMarketingDocument._search()` y `_order_rows()` | Si el dominio identifica solo ventas o cotizaciones, se omite el cálculo contable. |
| Detalle financiero | `_document_ctes()` y `_all_rows()` | Verificar clientes con facturas compartidas y notas de crédito. |
| Filtro u orden por importes | Consulta de resumen antes de paginar | Puede procesar todos los contactos elegibles. |

Las cuatro relaciones del formulario siguen siendo `One2many`. La optimización
comercial no garantiza que el cliente web espere a abrir cada pestaña para leerla.
Los resultados se calculan en cada consulta. Para medir el efecto del volumen,
comparar páginas, filtros y detalle con los mismos permisos y una cantidad
representativa de líneas de venta y factura. Ver [pruebas locales](ODOO_LOCAL.md).

El resumen usa el ID del contacto. El detalle usa IDs negativos para órdenes y
una fórmula que combina ID de movimiento y contacto para facturas y NC. Son
identificadores internos de las filas del reporte, no nuevos documentos.

Las relaciones `quotation_ids`, `sale_ids`, `invoice_ids` y `credit_note_ids`
seleccionan el detalle de cada pestaña. Los campos de vendedor de la orden,
estado, pago y motivo se consultan en los documentos originales.

`_depends` declara los campos de origen que deben sincronizarse con la base
antes de leer la consulta. Al añadir un dato SQL, hay que revisar también esta
lista. No es un proceso programado ni una tabla de resultados precalculados.

### Navegación y permisos

`action_open_tab()` recibe del botón el tipo de documento y devuelve un listado
filtrado por cliente. `action_open_document()` abre la orden, factura o NC
original tras comprobar lectura.

Las selecciones de contactos, órdenes y movimientos se construyen mediante el
ORM — la capa de acceso a datos de Odoo — antes de insertarse en el SQL. El grupo
del reporte no añade permisos sobre las aplicaciones originales. Si no existe
acceso de lectura al modelo de ventas o facturas, ese conjunto queda vacío.

Por eso, un cero puede significar que no hay documentos que cumplan los criterios
o que no son visibles para ese usuario. Las reglas personalizadas del servidor
deben comprobarse con usuarios representativos en staging.

## 6. Cómo comprobar y mantener el módulo

Para una revisión rápida desde la raíz del repositorio:

```powershell
python tools/validate_report_sql.py
```

Actualmente ejecuta pruebas locales de filtros, documentos agrupados, líneas
compartidas, devoluciones, conciliación de resumen y detalle y detección de
definiciones duplicadas como las que puede introducir un merge. También valida
que los nombres de modelo en XML coincidan exactamente con Python y que los
valores técnicos no incluyan espacios o saltos de línea adicionales.

El comprobador adapta los casts de PostgreSQL a SQLite y ejecuta plantillas SQL
con datos simulados. No carga el ORM ni valida una instalación real, permisos
personalizados, configuración contable o rendimiento en producción. Las pruebas
de `tests/` requieren Odoo y la base descrita en el README. En la versión
`18.0.1.2.3` pasaron las 25 pruebas de SQLite y las 17 de integración en
Odoo 18 Community local con PostgreSQL 16. Falta contrastar los permisos,
personalizaciones y el volumen de documentos de staging.

Al modificar el módulo, conviene seguir este orden:

1. Definir qué significa el nuevo dato y qué documentos incluye.
2. Actualizar la consulta compartida si cambia un criterio o cálculo.
3. Añadir campos Python, vistas XML y dependencias de lectura cuando corresponda.
4. Comprobar que los totales coincidan con el detalle y revisar accesos.
5. Actualizar la versión del manifiesto si se entrega una nueva versión funcional,
   actualizar el módulo en staging y contrastar con documentos reales.

El nombre técnico actual es **SolesMKT**. Renombrar la carpeta exige revisar las
referencias XML/CSV y la instalación existente. El origen `MKT` está tanto en el
dominio de Contactos como en el SQL: cambiar solo uno deja criterios distintos.

## 7. Posibilidades de ampliación

Las siguientes opciones son propuestas; no forman parte del comportamiento actual.

| Ampliación | Qué permitiría | Qué habría que definir o cambiar |
|---|---|---|
| Filtro de fechas | Consultar meses, trimestres o años. | Elegir fecha de cada documento y decidir cómo tratar una NC de otro período; aplicar el filtro al resumen y detalle. |
| Indicadores y gráficas | Comparar cotizado, vendido y facturado por vendedor. | Definir métricas y añadir vistas de gráfico/pivote o un tablero sobre los datos ya calculados. |
| Conversión de cotizaciones | Medir cuántas se convierten en ventas. | Registrar eventos o usar una fuente histórica fiable; los estados actuales no bastan para reconstruir todos los envíos. |
| Varias monedas | Incluir ventas fuera de USD. | Elegir moneda destino, fecha y tipo de cambio; convertir importes antes de sumarlos. |
| Varias compañías | Consolidar resultados del grupo. | Rediseñar la clave de cada fila o el agregado, además de la moneda y los permisos. |
| Agrupación por empresa | Unir actividad de matriz y contactos hijos. | Definir el cliente comercial, el vendedor del grupo y cómo evitar documentos duplicados. |
| Campañas y canales | Relacionar resultados con acciones de Marketing. | Añadir fuentes de datos y reglas de atribución, especialmente si un cliente tiene varios leads. |
| Cobros y cartera | Mostrar cobrado, pendiente y vencido. | Usar pagos, conciliaciones y vencimientos; la facturación neta actual no sustituye esos datos. |
| Más volumen de datos | Mantener una consulta ágil con muchos documentos. | Medir tiempos y planes SQL en PostgreSQL; evaluar índices, filtros o resultados precalculados según el problema observado. |

La base reutilizable es la consulta compartida entre resumen y detalle. Mantener
las reglas de negocio en un mismo lugar y probar su conciliación facilita añadir
información sin producir cifras distintas entre pantallas.
