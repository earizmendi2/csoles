def post_init_hook(env):
    """Al instalar: todos los contactos quedan con la lista de precios Soles."""
    env["res.partner"]._soles_assign_pricelist_to_all()
