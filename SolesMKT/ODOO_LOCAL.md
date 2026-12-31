# Probar SolesMKT en este equipo

Este entorno usa Odoo 18 Community, Python 3.12 y PostgreSQL 16 en Windows.
Funciona con una base independiente llamada `soles_local`. No descarga datos de
la empresa ni sincroniza cambios con staging.

## Abrir y editar

1. Presiona **Win + R**, pega `%LOCALAPPDATA%\SolesMKT-Odoo18` y pulsa Enter.
2. Haz doble clic en **Iniciar.cmd**. Abre [Odoo local](http://127.0.0.1:18069/web/login).
3. Entra con el usuario `admin`. La contraseña inicial está en
   `acceso-local.txt` dentro de esa misma carpeta. Mantenla privada.
4. Abre **Contactos → Datos de Marketing**.
5. Edita el proyecto en `Descargas\SolesMKT`. Guarda los archivos y ejecuta
   **Actualizar.cmd**. Espera a que termine y recarga con **Ctrl + F5**.
6. Antes de compartir cambios, ejecuta **Pruebas.cmd** y revisa el resumen.
   Al terminar la jornada ejecuta **Detener.cmd**.

| Lanzador | Qué hace |
|---|---|
| Iniciar.cmd | Inicia la base y el servidor local si hace falta y abre el navegador. |
| Actualizar.cmd | Reinicia el servidor local y ejecuta la actualización de SolesMKT con `-u`. |
| Pruebas.cmd | Actualiza el módulo y ejecuta las pruebas de Odoo con `--test-tags /SolesMKT`. |
| Detener.cmd | Detiene el servidor del laboratorio y su instancia de PostgreSQL. |

Guarda cualquier formulario abierto antes de actualizar o detener. Ejecuta un
lanzador a la vez. Si una actualización falla, corrige el archivo indicado en
`odoo.log` y vuelve a ejecutar **Actualizar.cmd**.

## Escenarios de prueba

La base inicial tiene 12,000 contactos ficticios con origen MKT y nombres
como `Laboratorio MKT 00004`. En los primeros 12 se alternan cotizaciones
enviadas, órdenes confirmadas, facturas y devoluciones completas. Los demás
permiten comprobar la paginación y los importes en cero. Este escenario mide
volumen de contactos y tiene pocos documentos contables.

Para comprobar una devolución, abre **Laboratorio MKT 00004**. Deben aparecer
400 USD de facturación original, 400 USD de nota de crédito y 0 USD netos.
Con 80 filas por página, la última página inicial comienza en la fila 11,921.

- **Cotizaciones.** En Ventas crea un borrador en USD para un contacto MKT
  sin ventas. Comprueba que aparece en el reporte. Al marcarlo enviado sigue
  contando una sola vez. Al confirmar, el mismo número pasa a Órdenes de venta.
- **Paginación.** Abre el listado por cliente, avanza a la segunda página y
  vuelve a la primera. Comprueba que no se pierdan ni repitan clientes.
- **Importes.** Ordena por importe vendido y filtra por clientes con facturación.
  El orden se calcula sobre el conjunto elegible. Puede tardar más que la vista inicial.
- **Detalle.** Abre un contacto con ventas y compara los totales contra las
  cotizaciones, órdenes, facturas y notas de crédito.
- **Permisos.** La cuenta inicial es administradora. Para reproducir restricciones,
  crea un usuario local con el grupo de Marketing y los accesos comerciales y
  contables que quieras evaluar.

## Qué queda separado

El enlace de directorio `addons\SolesMKT` apunta a la carpeta de trabajo.
Ambas rutas editan los mismos archivos. Si mueves el proyecto, hay que actualizar
el enlace. La base, el servidor y las contraseñas permanecen fuera del repositorio.
Evita copiar la carpeta del laboratorio a Git o al ZIP del módulo.

El complemento auxiliar `soles_local_fields` define el campo de selección
`x_studio_origen_de_cliente` en CRM y Contactos con las opciones `MKT` y `OTHER`.
Solo se usa en este laboratorio. En staging se conservan los campos reales de Studio.
La contabilidad de ejemplo usa USD y localización estadounidense. El idioma de
la interfaz es español de México. Las tareas programadas están desactivadas.

## Diagnóstico

- Si el navegador no conecta, ejecuta **Iniciar.cmd** y consulta `arranque.log`
  y `odoo.log` en la carpeta del laboratorio.
- PostgreSQL escucha en `127.0.0.1:55432`. Revisa `postgres.log` si no arranca.
- Para ejecutar solo las pruebas rápidas de SQLite, desde la raíz del proyecto
  en PowerShell usa `& "$env:LOCALAPPDATA\SolesMKT-Odoo18\python\python.exe" tools\validate_report_sql.py`.
- Este documento describe la instalación de este equipo. Los lanzadores y el
  servidor se guardan en el perfil de Windows y no forman parte del addon.
