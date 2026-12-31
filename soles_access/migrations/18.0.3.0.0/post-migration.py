from odoo import SUPERUSER_ID, api

OLD_QUICK = ("import", "print", "cog", "actions", "archive", "duplicate")


def _has(cr, table, column=None):
    cr.execute(
        "SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = COALESCE(%s, 'id')"
        " OR %s IS NULL AND table_name = %s LIMIT 1", (table, column, column, table))
    return bool(cr.fetchone())


def migrate(cr, version):
    """Pasa roles, pantallas, botones y usuarios de la 1.x y la 2.0 al modelo nuevo."""
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False, "soles_access_sync": True})
    if _has(cr, "soles_access_role", "can_print"):
        for cap in OLD_QUICK:
            cr.execute(f"""
                UPDATE soles_access_role SET quick_{cap} = CASE WHEN can_{cap} THEN 'allow' ELSE 'deny' END
            """)  # nombres fijos de esta lista
    # Exportar era el permiso de Odoo dentro del rol.
    cr.execute("""
        UPDATE soles_access_role r SET quick_export = CASE WHEN EXISTS (
            SELECT 1 FROM res_groups_soles_access_role_rel l
             WHERE l.soles_access_role_id = r.id AND l.res_groups_id = %s) THEN 'allow' ELSE 'deny' END
    """, [env.ref("base.group_allow_export").id])
    for cap in OLD_QUICK[:-1]:
        if _has(cr, "soles_access_screen", f"deny_{cap}"):
            cr.execute(f"UPDATE soles_access_screen SET quick_{cap} = 'deny' WHERE deny_{cap}")
    for cap in ("export", "duplicate"):
        if _has(cr, "soles_access_screen", f"deny_{cap}"):
            cr.execute(f"UPDATE soles_access_screen SET quick_{cap} = 'deny' WHERE deny_{cap}")
    if _has(cr, "soles_access_screen", "mode"):
        cr.execute("""
            UPDATE soles_access_screen
               SET perm_read = 'allow', perm_create = 'deny', perm_write = 'deny', perm_unlink = 'deny'
             WHERE mode = 'readonly'
        """)
    for table, mode, where in (
            ("soles_access_screen_allow_rel", "allow", ""), ("soles_access_screen_hide_rel", "deny", ""),
            ("soles_access_screen_line", "deny", "WHERE hidden")):
        if _has(cr, table, "screen_id"):
            cr.execute(f"""
                INSERT INTO soles_access_permission
                       (screen_id, element_id, mode, create_uid, write_uid, create_date, write_date)
                SELECT screen_id, element_id, %s, 1, 1, now(), now() FROM {table} {where}
                ON CONFLICT DO NOTHING
            """, [mode])
    # Un rol por persona. Los complementos se avisan en la bitácora: hoy son excepciones.
    extra = []
    if _has(cr, "soles_access_assignment", "origin"):
        cr.execute("""
            UPDATE res_users u SET soles_role_id = a.role_id FROM soles_access_assignment a
             WHERE a.user_id = u.id AND a.origin = 'job' AND u.soles_managed
        """)
        cr.execute("""
            SELECT a.user_id, r.name FROM soles_access_assignment a
              JOIN res_users u ON u.id = a.user_id JOIN soles_access_role r ON r.id = a.role_id
             WHERE a.origin = 'manual' AND u.soles_managed
               AND (a.date_to IS NULL OR a.date_to >= current_date)
        """)
        extra = cr.fetchall()
        cr.execute("UPDATE res_users SET soles_role_id = NULL WHERE soles_managed IS NOT TRUE")
    if _has(cr, "soles_access_role", "is_extra"):
        cr.execute("UPDATE soles_access_role SET active = false WHERE is_extra")
    env.invalidate_all()
    env.registry.clear_cache()
    env["res.groups"]._soles_seed_automatic()
    basic = env["soles.access.role"]._basic_role()
    cr.execute("UPDATE soles_access_role SET parent_id = NULL WHERE id = %s", [basic.id])
    cr.execute("UPDATE soles_access_role SET parent_id = %s WHERE id != %s", [basic.id, basic.id])
    # El respaldo ahora recuerda el rol; los anteriores se restauran sin rol.
    env.invalidate_all()
    for user_id, name in extra:
        env["soles.access.log"]._add("warning", (
            f"Tenía el complemento «{name}». Ya no hay complementos: agrégale una excepción."),
            env["res.users"].browse(user_id))
    cron = env.ref("soles_access.cron_access_usage", raise_if_not_found=False)
    if cron:
        cron.unlink()
    cron = env.ref("soles_access.cron_access_sync", raise_if_not_found=False)
    if cron:
        cron.name = "Accesos Soles: terminar excepciones y corregir permisos"
