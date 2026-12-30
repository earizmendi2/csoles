# Cambios del módulo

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
