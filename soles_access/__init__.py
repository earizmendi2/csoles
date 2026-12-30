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
    """Borra los permisos de lectura creados según los módulos instalados."""
    env["ir.model.access"].search([("name", "=like", "soles_access lectura %")]).unlink()
