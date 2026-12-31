def migrate(cr, version):
    """Lo que venía en código pasa a ser de Soles: se conserva y se puede limpiar en Grupos."""
    cr.execute("""
        DELETE FROM ir_model_data d USING ir_model_access a, ir_model_data g
         WHERE d.module = 'soles_access' AND d.model = 'ir.model.access' AND a.id = d.res_id
           AND g.module = 'soles_access' AND g.model = 'res.groups' AND g.res_id = a.group_id
           AND g.name != 'group_access_manager'
    """)
    cr.execute("""
        DELETE FROM ir_model_data d USING ir_rule r, rule_group_rel l, ir_model_data g
         WHERE d.module = 'soles_access' AND d.model = 'ir.rule' AND r.id = d.res_id
           AND l.rule_group_id = r.id AND g.module = 'soles_access' AND g.model = 'res.groups'
           AND g.res_id = l.group_id AND g.name != 'group_access_manager'
    """)
    cr.execute("""
        DELETE FROM ir_model_data
         WHERE module = 'soles_access' AND model = 'res.groups' AND name != 'group_access_manager'
    """)
    # Vistas de campos que ya no existen: se quitan antes para que no estorben al actualizar.
    cr.execute("""
        DELETE FROM ir_ui_view WHERE id IN (
            SELECT res_id FROM ir_model_data
             WHERE module = 'soles_access' AND model = 'ir.ui.view')
    """)
    cr.execute("DELETE FROM ir_model_data WHERE module = 'soles_access' AND model = 'ir.ui.view'")
