{
    "name": "Control de Precios",
    "version": "18.0.1.6.0",
    "summary": "Niveles de cliente por categoría, reglas con rangos de descuento, "
               "excepciones por cliente, aprobaciones multinivel, métricas y API.",
    "description": """
Control de Precios (Soles):

* Niveles de cliente (Gold, Silver, ...) con reglas por categoría, subcategoría,
  marca o SKU (de lo general a lo particular) y rango mínimo / máximo de descuento.
* Nivel distinto por categoría para cada cliente + nivel por defecto.
* Excepciones directas al cliente: % de descuento (SKU, marca, categoría) o
  precio fijo (solo SKU), con resolución de conflictos y "gana el más reciente".
* Cotización: precio de lista, origen del precio, rango y descuento aplicado.
* Aprobación multinivel cuando el vendedor sale del rango; la cotización queda
  bloqueada (enviar, imprimir, confirmar, portal) hasta su aprobación.
* Foto del descuento al vender y reporte de métricas por vendedor / nivel.
* Métodos públicos para controlar todo por la API externa de Odoo (XML-RPC / JSON-RPC).
""",
    "author": "Soles TI",
    "category": "Sales/Sales",
    "license": "LGPL-3",
    "depends": ["sale_management", "mail", "resource"],
    "data": [
        "security/soles_pricing_security.xml",
        "security/ir.model.access.csv",
        "data/soles_pricing_data.xml",
        "views/soles_brand_views.xml",
        "views/product_views.xml",
        "views/soles_level_views.xml",
        "views/soles_partner_exception_views.xml",
        "views/res_partner_views.xml",
        "views/soles_approval_views.xml",
        "views/sale_order_views.xml",
        "views/product_pricelist_views.xml",
        "report/soles_discount_report_views.xml",
        "wizard/soles_exception_conflict_wizard_views.xml",
        "wizard/soles_approval_decision_wizard_views.xml",
        "wizard/soles_field_migration_wizard_views.xml",
        "wizard/soles_approval_send_wizard_views.xml",
        "wizard/soles_approval_reassign_wizard_views.xml",
        "views/soles_approval_team_views.xml",
        "views/soles_level_assignment_views.xml",
        "report/soles_approval_time_report_views.xml",
        "views/res_config_settings_views.xml",
        "views/soles_menus.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
}
