from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    cr.execute("SELECT to_regclass('soles_access_hidden_v1')")
    if cr.fetchone()[0]:
        cr.execute("""
            INSERT INTO soles_access_screen_hide_rel (screen_id, element_id)
            SELECT screen_id, element_id FROM soles_access_hidden_v1 ON CONFLICT DO NOTHING
        """)
        cr.execute("DROP TABLE soles_access_hidden_v1")
        env.invalidate_all()
    env["soles.access.role"].with_context(active_test=False).search([])._load_initial_screens()
