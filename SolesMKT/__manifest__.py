{
    'name': 'Datos de Marketing',

    'version': '18.0.1.2.2',

    'summary': (
        'Seguimiento comercial y financiero '
        'de contactos provenientes de Marketing'
    ),

    'description': """
        Módulo desarrollado para Corporativo Global Soles.

        Permite consultar información comercial y financiera
        de los contactos provenientes de Marketing.

        Funcionalidades:

        - Transferencia del origen del cliente desde CRM.
        - Consulta individual por contacto.
        - Vendedor actualmente asignado.
        - Cantidad de cotizaciones en borrador y enviadas.
        - Importe total cotizado.
        - Cantidad de órdenes de venta confirmadas.
        - Importe total vendido.
        - Facturación original.
        - Notas de crédito.
        - Facturación neta.
        - Importes en USD con impuestos incluidos.
        - Acceso mediante grupo de seguridad personalizado.
    """,

    'author': 'Corporativo Global Soles - Sistemas',

    'category': 'Sales/CRM',

    'license': 'LGPL-3',

    # Aplicaciones de Odoo que deben estar disponibles antes de cargar el addon.
    'depends': [
        'base',
        'contacts',
        'crm',
        'sale_management',
        'account',
    ],

    # El orden importa: crear el grupo antes de sus permisos y la acción antes del menú.
    'data': [
        'security/marketing_security.xml',
        'security/ir.model.access.csv',
        'views/marketing_report_views.xml',
        'views/marketing_menu.xml',
    ],

    'installable': True,

    'application': False,

    'auto_install': False,
}
