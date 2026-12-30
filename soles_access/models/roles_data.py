"""Roles iniciales de Soles. Solo se crean al instalar; después se editan en pantalla."""

# Los grupos __export__ y studio_customization son los que ya existen en la base de Soles.
PRICE_C = ("__export__.res_groups_192_6c23f25e", "Ventas / *Entrega Autorizada (Precio C)")
PRICE_B = ("__export__.res_groups_193_6e48906a", "Ventas / Gerentes (copia) (Precio B)")
PRICE_A = ("__export__.res_groups_232_d14ea2e2", "Ventas / Precio A")
WAREHOUSE_CHANGE = ("soles_custom.group_permitir_cambio_almacen", "Ventas / Cambio de almacén")
SALES_MENUS = ("__export__.res_groups_229_438d50c4", "Ventas / Usuario")
SALES_MOD = (
    "studio_customization.ventas_mod_comercial_755e141a-f279-4ba9-bc4c-1a0bedfdc820",
    "Ventas / *Mod. Comercial en S.O",
)
CUSTOMER_INVOICES = ("__export__.res_groups_88_d6774b47", "Ventas / *Ver factura cliente")
TICKETS = ("__export__.res_groups_196_eab905b5", "Helpdesk / Usuario (copia)")
ALL_SALES = ("sales_team.group_sale_salesman_all_leads", "Ventas / Todos los documentos")
STOCK_READER = ("soles_access.group_stock_reader", "Consulta de existencias y entregas")
SALES_READER = ("soles_access.group_sales_reader", "Consulta de pedidos")
STOCK_USER = ("stock.group_stock_user", "Inventario / Usuario")
WAREHOUSE_KEEPER = ("__export__.res_groups_187_b5044985", "Inventario / Almacenista")
STOCK_REPORTS = ("__export__.res_groups_79_91b32987", "Inventario / *Ver Informes")
SALES_DETAIL = ("__export__.res_groups_91_5cc1695d", "Ventas / *Ver Ventas Detalle")
BRANCH_MANAGER = ("__export__.res_groups_237_14db421e", "Ventas / Gerentes Sucursal")
SALES_MANAGER = ("__export__.res_groups_236_f7999a36", "Ventas / Gerentes")
EXPORT = ("base.group_allow_export", "Exportar")

SALES = [ALL_SALES, SALES_MENUS, SALES_MOD, PRICE_C, CUSTOMER_INVOICES, TICKETS, STOCK_READER]

ROLES = [
    {
        "code": "basico", "sequence": 1, "name": "Acceso básico",
        "description": "Solo lo que trae un usuario interno. Es el mínimo cuando no hay otro rol.",
        "groups": [], "jobs": [],
    },
    {
        "code": "ventas", "sequence": 10, "name": "Ventas",
        "description": "Cotiza, confirma pedidos, da de alta clientes y consulta existencias. "
                       "No valida almacén, no exporta y no borra.",
        "groups": SALES,
        "jobs": [
            "Representante Técnico de Ventas", "Ejecutiva de Cuentas Clave",
            "Ejecutivo de Servicio al Cliente",
            "Ingeniero de Sistemas de Almacenamiento de Energía", "Analista Comercial",
        ],
    },
    {
        "code": "gerente_sucursal", "sequence": 20, "name": "Gerente de sucursal",
        "description": "Lo de Ventas, más precio B, cambio de almacén y reportes de ventas.",
        "groups": SALES + [PRICE_B, BRANCH_MANAGER, WAREHOUSE_CHANGE, SALES_DETAIL],
        "jobs": ["Gerente de Sucursal"],
    },
    {
        "code": "gerente_comercial", "sequence": 30, "can_archive": True, "name": "Gerente comercial",
        "description": "Administra Ventas en todas las sucursales y puede exportar. "
                       "No factura, no paga y no mueve inventario.",
        "groups": SALES + [
            PRICE_A, SALES_MANAGER, WAREHOUSE_CHANGE, SALES_DETAIL, EXPORT,
            ("sales_team.group_sale_manager", "Ventas / Administrador"),
        ],
        "jobs": ["Gerente Comercial"],
    },
    {
        "code": "almacen", "sequence": 40, "name": "Almacén y logística",
        "description": "Valida entradas, salidas y traspasos. No ajusta existencias ni edita precios.",
        "groups": [STOCK_USER, WAREHOUSE_KEEPER, SALES_READER, TICKETS],
        "jobs": ["Encargado de Almacén", "Auxiliar de Logística"],
        "operations": ["stock_validate", "stock_scrap"],
    },
    {
        "code": "supervisor_almacen", "sequence": 50, "name": "Supervisor de operaciones",
        "can_archive": True,
        "description": "Lo de Almacén, más ajustes de existencias y reportes de inventario.",
        "groups": [STOCK_USER, WAREHOUSE_KEEPER, STOCK_REPORTS, SALES_MENUS, ALL_SALES, TICKETS],
        "jobs": ["Supervisor de Operaciones", "Jefe de Operaciones y Logística",
                 "Gerente de Operaciones"],
        "operations": ["stock_validate", "stock_scrap", "stock_adjust"],
    },
    {
        "code": "extra_precio_b", "sequence": 100, "name": "Complemento: Precio B", "extra": True,
        "description": "Para vendedores autorizados a vender en precio B.", "groups": [PRICE_B],
    },
    {
        "code": "extra_precio_a", "sequence": 110, "name": "Complemento: Precio A", "extra": True,
        "description": "Para usuarios autorizados a vender en precio A.", "groups": [PRICE_A],
    },
    {
        "code": "extra_cambio_almacen", "sequence": 120, "name": "Complemento: Cambio de almacén",
        "extra": True, "description": "Permite cambiar el almacén de entrega del pedido.",
        "groups": [WAREHOUSE_CHANGE],
    },
    {
        "code": "extra_exportar", "sequence": 130, "name": "Complemento: Exportar", "extra": True,
        "description": "Permite exportar registros. Conviene darlo con fecha de fin.",
        "groups": [EXPORT],
    },
]

# Catálogos y listas que la orden de entrega o el pedido leen al abrirse.
OPTIONAL_READS = {
    "soles_access.group_stock_reader": [
        "repair.order", "stock.lot", "stock.package_level", "stock.quant.package",
        "l10n_mx_edi.customs.regime", "l10n_mx_edi.customs.document.type",
        "l10n_mx_edi.hazardous.material",
    ],
    "soles_access.group_sales_reader": [
        "sale.order", "sale.order.line", "sale.order.option", "crm.tag",
        "soles.approval.request", "soles.partner.exception", "account.move.line",
    ],
}
