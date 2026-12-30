"""Revisa cada método que se pide desde fuera de Odoo.

El navegador, XML-RPC y JSON-RPC pasan por get_public_method antes de ejecutar un
método. Ahí se revisa lo que el rol bloquea; las llamadas internas no pasan por aquí,
así que ocultar un botón no rompe los procesos que lo usan por dentro.
"""
import functools

from odoo.addons.web.controllers import dataset
from odoo.service import model as service_model


def _guard(original):
    @functools.wraps(original)
    def get_public_method(model, name):
        method = original(model, name)
        if "soles.access.screen" in model.env and not name.startswith("web_") \
                and model.env.uid and not model.env.su:
            model.env["soles.access.screen"]._check_rpc(model._name, name)
        return method

    get_public_method._soles_access = True
    return get_public_method


def install():
    for module in (service_model, dataset):
        if not getattr(module.get_public_method, "_soles_access", False):
            module.get_public_method = _guard(module.get_public_method)
