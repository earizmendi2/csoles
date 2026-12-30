def migrate(cr, version):
    """Los roles de la 1.0 conservan lo suyo; los complementos no dan nada por sí solos."""
    cr.execute("""
        UPDATE soles_access_role
           SET can_import = false, can_print = false, can_actions = false,
               can_archive = false, can_duplicate = false, can_cog = false
         WHERE is_extra
    """)
    cr.execute("""
        UPDATE soles_access_role SET can_archive = true
         WHERE code IN ('gerente_comercial', 'supervisor_almacen')
    """)
