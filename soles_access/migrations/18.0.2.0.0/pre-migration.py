def migrate(cr, version):
    """Los permisos de lectura fijos se sustituyen por los que calcula cada rol."""
    cr.execute("DELETE FROM ir_model_access WHERE name LIKE 'soles_access lectura %'")
    # Botones ocultos de la 1.1: se guardan para pasarlos a la lista nueva.
    cr.execute("SELECT to_regclass('soles_access_screen_line')")
    if cr.fetchone()[0]:
        cr.execute("""
            CREATE TABLE soles_access_hidden_v1 AS
            SELECT screen_id, element_id FROM soles_access_screen_line WHERE hidden
        """)
