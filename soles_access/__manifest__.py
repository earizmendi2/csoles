{
    "name": "Soles - Control de Accesos por Puesto",
    "version": "18.0.2.0.0",
    "summary": "Roles por puesto, control de pantallas y candados en el servidor",
    "description": "Asigna los permisos según el puesto del empleado, bloquea acciones críticas "
                   "en el servidor, controla botones por rol y deja bitácora.",
    "author": "Soles TI",
    "category": "Administration",
    "license": "LGPL-3",
    "depends": ["base_setup", "base_import", "mail", "hr", "crm", "sale_stock", "purchase_stock", "stock_account"],
    "data": [
        "security/groups.xml",
        "security/ir.model.access.csv",
        "data/operations.xml",
        "data/cron.xml",
        "wizards/assign_views.xml",
        "views/screen_views.xml",
        "views/role_views.xml",
        "views/user_views.xml",
        "views/control_views.xml",
        "views/settings_views.xml",
        "views/menus.xml",
        "data/sync.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "soles_access/static/src/screen_access.js",
            "soles_access/static/src/screen_access.xml",
        ],
        # Odoo 18 carga la tabla dinámica en un paquete aparte.
        "web.assets_backend_lazy": [
            "soles_access/static/src/pivot_access.js",
            "soles_access/static/src/pivot_access.xml",
        ],
    },
    "post_load": "post_load",
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    "application": True,
}
