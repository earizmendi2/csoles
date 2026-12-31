"""Obtiene el plan PostgreSQL del listado con estimaciones por defecto.

Ejecutar en Odoo.sh, desde Shell y con la base de staging seleccionada:
    odoo-bin shell --no-http < /ruta/a/este/archivo.py

Sin SOLES_MKT_PROFILE_UID lista los usuarios del grupo. Para obtener el plan,
repetir con SOLES_MKT_PROFILE_UID igual al ID del usuario afectado.

SOLES_MKT_PROFILE_COMPANY_ID permite elegir la compañía que se usó en pantalla.
Si se omite, se usa la compañía principal del usuario y se imprime su ID.
No modifica registros ni cancela consultas. SOLES_MKT_ANALYZE=1 ejecuta el SELECT en staging.
SOLES_MKT_WATCH=1 toma 30 muestras de actividad sin ejecutar el listado ni mostrar SQL.
"""

import os
import time


def watch_activity(cr):
    """Muestreo de solo lectura. No imprime consultas, nombres ni valores de negocio."""
    print('Abre Datos de Marketing una vez. Observando 30 muestras en UTC.', flush=True)
    for sample in range(30):
        cr.execute('SELECT pg_stat_clear_snapshot()')
        cr.execute("""
            SELECT pid, round(extract(epoch FROM clock_timestamp() - query_start)::numeric, 2),
                   wait_event_type, wait_event, pg_blocking_pids(pid),
                   CASE WHEN position('soles_marketing_report' in query) > 0
                          OR position('soles_marketing_document' in query) > 0
                          OR position('marketing_contacts AS' in query) > 0
                        THEN 'SolesMKT' ELSE 'otra' END
            FROM pg_stat_activity
            WHERE datname = current_database() AND pid <> pg_backend_pid()
              AND state = 'active' AND backend_type = 'client backend'
            ORDER BY query_start
        """)
        rows = cr.fetchall()
        print(time.strftime('%H:%M:%S UTC', time.gmtime()), 'activas visibles:', len(rows),
              'posibles SolesMKT:', sum(row[-1] == 'SolesMKT' for row in rows), flush=True)
        for pid, seconds, kind, event, blockers, label in rows:
            if label == 'SolesMKT' or seconds >= 1:
                print(' ', label, 'PID', pid, 'segundos', seconds, 'espera', kind, event,
                      'bloqueadores', blockers, flush=True)
        if sample < 29:
            time.sleep(1)


def profile(shell_env):
    from odoo import api
    from odoo.tools import SQL

    requested_user = os.environ.get('SOLES_MKT_PROFILE_UID')
    user_id = int(requested_user) if requested_user else None

    # Un cursor nuevo permite imponer solo lectura antes de cualquier consulta.
    with shell_env.registry.cursor() as cr:
        try:
            cr.execute('SET TRANSACTION READ ONLY')
            cr.execute("SET LOCAL statement_timeout = '15s'")
            cr.execute("SET LOCAL lock_timeout = '3s'")
            cr.execute("SELECT name, state, latest_version FROM ir_module_module WHERE name = 'SolesMKT'")
            print('Módulo / estado / versión instalada:', cr.fetchall(), flush=True)
            cr.execute('SHOW server_version')
            print('PostgreSQL:', cr.fetchone()[0], flush=True)
            if os.environ.get('SOLES_MKT_WATCH') == '1':
                watch_activity(cr)
                return

            # La shell administrativa puede listar miembros sin alterar sus permisos.
            cr.execute("""
                SELECT DISTINCT users.id, users.login
                FROM res_users users
                JOIN res_groups_users_rel membership ON membership.uid = users.id
                JOIN ir_model_data external_id ON external_id.res_id = membership.gid
                    AND external_id.model = 'res.groups'
                WHERE users.active AND external_id.module = 'SolesMKT'
                    AND external_id.name = 'group_marketing_report_user'
                ORDER BY users.id
            """)
            members = cr.fetchall()
            if user_id is None:
                print('Usuarios del grupo del reporte (ID, login):', members, flush=True)
                print('Repetir con SOLES_MKT_PROFILE_UID=ID del usuario afectado.', flush=True)
                return

            user_env = api.Environment(cr, user_id, {})
            if not user_env.user.exists():
                raise ValueError(f'No existe el usuario {user_id}.')
            company_id = int(os.environ.get('SOLES_MKT_PROFILE_COMPANY_ID') or user_env.user.company_id.id)
            report_env = api.Environment(cr, user_id, {'allowed_company_ids': [company_id]})
            print('Usuario:', user_id, '| Compañía:', company_id, flush=True)

            report = report_env['soles.marketing.report']
            if not report.has_access('read'):
                print(f'El usuario {user_id} no tiene acceso de lectura al reporte.', flush=True)
                print('Usuarios del grupo del reporte (ID, login):', members, flush=True)
                return
            # Construye el SELECT con reglas de acceso y orden del modelo. No read/search_read.
            query = report._search([], limit=80, order=report._order)
            names = (
                'id', 'partner_id', 'currency_id', 'company_id', 'customer_origin',
                'user_id', 'quotation_count', 'quotation_amount', 'sale_count',
                'sale_amount', 'invoice_count', 'invoiced_amount',
                'credit_note_count', 'credit_note_amount', 'net_invoiced_amount',
            )
            statement = query.select(*(SQL.identifier(report._table, name) for name in names))
            if os.environ.get('SOLES_MKT_ANALYZE') == '1':
                print('Plan real del listado en solo lectura, máximo 15 segundos.', flush=True)
                cr.execute(SQL('EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) %s', statement))
            else:
                print('Plan estimado, sin ejecutar el listado.', flush=True)
                cr.execute(SQL('EXPLAIN (ANALYZE FALSE, COSTS TRUE, FORMAT TEXT) %s', statement))
            for row in cr.fetchall():
                print(row[0])
        finally:
            cr.rollback()


if __name__ == '__main__':
    shell_env = globals().get('env')
    if shell_env is None:
        raise SystemExit('Ejecutar con odoo-bin shell --no-http < tools/profile_marketing_report.py')
    profile(shell_env)
