# Cambios del módulo

## 18.0.1.2.3 — Rendimiento del listado con volumen contable

- Obtiene la página de contactos desde las columnas visibles del ORM.
- Evita volver a cruzar las cantidades facturadas con cada línea de pedido.
  Se comprueba cobertura solo cuando la orden no está marcada como facturada.
- Añade una prueba de cantidades parciales y facturas ocultas, y un modo
  de observación de actividad en PostgreSQL mediante `SOLES_MKT_WATCH=1`.
- Validación local con 12,000 contactos, 60,000 órdenes y 600,000 líneas
  contables sintéticas. Las 80 filas de la primera página coincidieron con
  la versión anterior en dos escenarios. Pendiente de verificación en staging.


## 18.0.1.2.2 — Cotizaciones en borrador y enviadas

- Incluye ambos estados en el conteo, el importe, la pestaña y el botón.
- Al confirmar, el documento pasa a ventas sin duplicar el importe. Las canceladas
  siguen excluidas. Se conserva el contacto exacto, la compañía actual y la moneda USD.
- Añade una prueba del ciclo comercial con el ORM de Odoo.


## 18.0.1.2.1 — Validación con Odoo local

- Conserva la factura original y la nota de crédito cuando Odoo deja
  `is_downpayment` vacío en líneas normales. Los anticipos siguen excluidos
  de la comprobación de cantidades.
- Contrasta páginas con el orden real del ORM, incluido el desempate de Contactos.
- Añade la guía del entorno de pruebas de Windows y un caso de regresión SQL.


## 18.0.1.2.0 — Consultas por página y cliente

- Pagina contactos mediante el ORM antes de calcular importes cuando el dominio,
  las reglas y el orden lo permiten. El conteo simple omite ventas y contabilidad.
- Acota el detalle por cliente y separa cotizaciones y ventas de la facturación.
- Agrupa ventas en una pasada y reutiliza los movimientos relevantes dentro del SQL.
- Requiere PostgreSQL 12+. No añade tablas persistentes, tareas ni permisos.
- Incluye pruebas de equivalencia y medición real opcional en staging.


## 18.0.1.1.3 — Entrega consolidada de la consulta optimizada

- Conserva la optimización de 18.0.1.1.2: filtro temprano por contactos MKT,
  cantidades agrupadas por línea y unidad y reparto de documentos relacionados.
- Incluye las herramientas de diagnóstico de solo lectura, con selección
  explícita del usuario autorizado y de la compañía.
- Añade `RELEASE.json` y un verificador de archivos para detectar despliegues
  mezclados o incompletos, incluso si solo se actualizó el manifiesto.
- Añade la generación del paquete con `python tools/build_release.py`.

El plan recibido de staging el 30/12/2026 contenía la consulta anterior, con
sumas correlacionadas por línea y órdenes sin el filtro temprano MKT. Esta
entrega permite comprobar que los archivos optimizados sí llegaron al servidor.
Las 18 pruebas locales validan los casos simulados. El rendimiento de esta
consulta con la base real requiere volver a medir el plan y la apertura en staging.

## 18.0.1.1.2 — Preparada para validar en staging

- Filtra las órdenes por contactos MKT antes de calcular sus totales.
- Calcula las cantidades facturadas por línea y unidad mediante agrupaciones,
  evitando las sumas repetidas por cada línea de cada orden.
- Limita el reparto a documentos relacionados con las órdenes seleccionadas y
  sus notas de crédito. Conserva la proporción de las órdenes ajenas a Marketing
  cuando comparten una factura.
- Conserva las correcciones de XML de la versión anterior y los accesos de
  lectura del resumen y los desgloses.
- Amplía las pruebas locales para cubrir facturas compartidas, prioridad de
  enlaces de NC, cobertura de todas las líneas y unidades de medida.

Validación: 18 pruebas locales con datos simulados, sintaxis Python, XML y
referencias técnicas. La instalación, los permisos efectivos y el rendimiento
con la base real deben validarse en Odoo 18 staging. Esta entrega no demuestra
por sí sola la causa de la espera observada en el servidor.

## 18.0.1.1.1

- Corrige espacios y saltos de línea en nombres técnicos y valores de acciones
  XML que impedían instalar las vistas.
- Añade comprobaciones de coincidencia exacta entre modelos Python y XML.
