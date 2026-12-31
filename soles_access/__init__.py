from . import controllers
from . import models
from . import rpc_guard
from . import wizards


def post_load():
    rpc_guard.install()


def post_init_hook(env):
    """Deja listo el rol mínimo. No asigna roles ni cambia permisos de nadie."""
    env["soles.access.role"]._basic_role()
    env["res.groups"]._soles_seed_automatic()


def uninstall_hook(env):
    """Borra los grupos de lectura que el módulo creó."""
    roles = env["soles.access.role"].with_context(active_test=False).search([])
    users = env["res.users"].with_context(active_test=False).search([("soles_group_id", "!=", False)])
    env["soles.access.profile"]._drop_technical(roles.group_id | users.soles_group_id)
