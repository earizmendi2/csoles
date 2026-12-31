from . import controllers
from . import models
from . import rpc_guard
from . import wizards


def post_load():
    rpc_guard.install()


def post_init_hook(env):
    """Crea los roles iniciales. No asigna roles ni cambia permisos de nadie."""
    env["soles.access.role"]._load_initial_roles()


def uninstall_hook(env):
    """Borra los grupos de lectura que el módulo creó para cada rol."""
    roles = env["soles.access.role"].with_context(active_test=False).search([])
    roles._drop_technical(roles.group_id)
