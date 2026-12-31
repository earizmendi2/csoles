{
    "name": "Soles - Accesos",
    "version": "18.0.3.0.0",
    "summary": "Roles con permisos por módulo, pantalla y botón, excepciones por usuario y revisión de grupos",
    "description": "Un rol por persona, permisos que se eligen de listas leídas de Odoo, registros propios "
                   "o del equipo, excepciones con motivo y limpieza de grupos con respaldo.",
    "author": "Soles TI",
    "category": "Administration",
    "license": "LGPL-3",
    "depends": ["base_setup", "base_import", "mail", "hr", "sales_team"],
    "data": [
        "security/groups.xml",
        "security/ir.model.access.csv",
        "data/cron.xml",
        "wizards/wizard_views.xml",
        "views/screen_views.xml",
        "views/exception_views.xml",
        "views/user_views.xml",
        "views/role_views.xml",
        "views/group_views.xml",
        "views/log_views.xml",
        "views/settings_views.xml",
        "views/menus.xml",
        "data/sync.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "soles_access/static/src/screen_access.js",
            "soles_access/static/src/screen_access.xml",
            "soles_access/static/src/soles_access.scss",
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
