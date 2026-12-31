"""Catálogo que se llena solo: botones, acciones, reportes y a quién pertenece cada registro."""
from lxml import etree

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SolesAccessElement(models.Model):
    _name = "soles.access.element"
    _description = "Botón, acción o reporte de una pantalla"
    _order = "model_id, kind desc, name"
    _rec_names_search = ["name", "object_method"]

    model_id = fields.Many2one("ir.model", "Pantalla", required=True, ondelete="cascade", index=True)
    model = fields.Char(related="model_id.model", store=True, index=True)
    kind = fields.Selection(
        [("button", "Botón"), ("action", "Acción del engrane"), ("report", "Imprimir")],
        "Tipo", required=True)
    button_type = fields.Selection([("object", "Método"), ("action", "Acción")])
    technical = fields.Char("Nombre técnico", required=True)
    name = fields.Char("Texto en pantalla", required=True)
    object_method = fields.Char(
        "Objeto y método", compute="_compute_object_method", store=True,
        help="Lo que se ejecuta. En acciones y reportes, su identificador en Odoo.")
    is_nav = fields.Boolean(
        "Solo navega", help="Botón de estadística: abre registros relacionados, no ejecuta nada.")
    is_manual = fields.Boolean(
        "Agregado a mano", help="Se bloqueó escribiendo el objeto y el método.")
    active = fields.Boolean(default=True)

    _sql_constraints = [(
        "element_uniq", "unique(model_id, kind, button_type, technical)",
        "El elemento ya está en el catálogo.")]

    @api.depends("name", "object_method")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f"{rec.name} ({rec.object_method})" if rec.object_method else rec.name

    @api.depends("model", "technical", "kind", "button_type")
    def _compute_object_method(self):
        Actions = self.env["ir.actions.actions"].sudo()
        for rec in self:
            text = f"{rec.model}.{rec.technical}"
            if rec.button_type != "object":
                text = rec.technical
                action = Actions.browse(int(text)).exists() if (text or "").isdigit() else Actions
                if action:
                    action = self.env[action.type].sudo().browse(action.id)
                    text = action.get_external_id().get(action.id) or _("acción %s", action.id)
            rec.object_method = text

    def _key(self):
        return (self.kind, self.button_type or False, self.technical)

    @api.model
    def _walk_buttons(self, node, model_name):
        """Botones de la vista con el modelo al que pertenecen (también en sublistas)."""
        for child in node.iterchildren(tag=etree.Element):
            if child.tag == "field":
                field = model_name in self.env and self.env[model_name]._fields.get(child.get("name"))
                if field and field.relational and len(child):
                    yield from self._walk_buttons(child, field.comodel_name)
                    continue
            if child.tag in ("button", "a") and child.get("name") \
                    and child.get("type") in ("object", "action"):
                yield child, model_name
            yield from self._walk_buttons(child, model_name)

    @api.model
    def _scan(self, model_name):
        """Actualiza el catálogo de una pantalla. Un método con varios botones es un solo elemento."""
        if model_name not in self.env:
            return self.browse()
        model = self.env["ir.model"]._get(model_name)
        found, navigates = {}, {}
        views = self.env["ir.ui.view"].sudo().search([
            ("model", "=", model_name), ("type", "in", ("form", "list", "kanban")),
            ("mode", "=", "primary")])
        for view in views:
            try:
                arch = etree.fromstring(view.get_combined_arch())
            except Exception:  # una vista rota no debe impedir configurar las demás
                continue
            for node, node_model in self._walk_buttons(arch, model_name):
                if node_model != model_name:
                    continue
                label = node.get("string") or " ".join("".join(node.itertext()).split())
                if not label:
                    label = node.get("title") or node.get("help") or ""
                    inner = node.find(".//field")
                    if not label and inner is not None:
                        label = inner.get("string") or ""
                        field = self.env[model_name]._fields.get(inner.get("name"))
                        if not label and field:
                            label = field._description_string(self.env) or ""
                key = ("button", node.get("type"), node.get("name"))
                found.setdefault(key, [])
                is_nav = "oe_stat_button" in (node.get("class") or "").split()
                navigates[key] = navigates.get(key, True) and is_nav
                if label and label not in found[key]:
                    found[key].append(label)
        bindings = self.env["ir.actions.actions"].sudo()._get_bindings(model_name)
        for binding, kind in (("action", "action"), ("report", "report")):
            for action in bindings.get(binding, ()):
                found[(kind, False, str(action["id"]))] = [action["name"]]
        catalog = self.sudo().with_context(active_test=False).search([("model_id", "=", model.id)])
        by_key = {(e.kind, e.button_type, e.technical): e for e in catalog}
        for key, labels in found.items():
            name = " / ".join(labels[:4]) or key[2]
            if key in by_key:
                element = by_key.pop(key)
                nav = navigates.get(key, False)
                if element.name != name or not element.active or element.is_nav != nav:
                    element.write({"name": name, "active": True, "is_nav": nav})
            else:
                self.sudo().create({
                    "model_id": model.id, "kind": key[0], "button_type": key[1],
                    "technical": key[2], "name": name, "is_nav": navigates.get(key, False)})
        gone = self.browse([e.id for e in by_key.values()]).sudo()
        gone.filtered(lambda e: e.active and not e.is_manual).write({"active": False})
        return self.sudo().search([("model_id", "=", model.id)])

    @api.model_create_multi
    def create(self, vals_list):
        """Desde la pantalla solo se agrega por objeto y método, y el método debe existir."""
        if self.env.su:
            return super().create(vals_list)
        records = self.browse()
        for vals in vals_list:
            model = self.env["ir.model"].sudo().browse(vals.get("model_id")).model
            records |= self._from_method(model, vals.get("technical")).sudo(False)
        return records

    @api.model
    def name_create(self, name):
        """Al escribir «sale.order.action_confirm» en un campo de botón."""
        model, _dot, method = (name or "").strip().rpartition(".")
        element = self._from_method(model or self.env["ir.model"].sudo().browse(
            self.env.context.get("default_model_id")).model, method)
        return element.id, element.display_name

    @api.model
    def _from_method(self, model_name, method):
        """Elemento de un objeto y método, tenga o no un botón en pantalla."""
        model_name, method = (model_name or "").strip(), (method or "").strip().removesuffix("()")
        if model_name not in self.env:
            raise UserError(_("No existe el objeto «%s».", model_name))
        elements = self._scan(model_name)
        found = elements.filtered(
            lambda e: e.kind == "button" and e.button_type == "object" and e.technical == method)
        if found:
            return found
        if not method or method.startswith("_") or not callable(getattr(type(self.env[model_name]), method, None)):
            raise UserError(_(
                "«%(model)s» no tiene un método «%(method)s» que se pueda usar desde la pantalla.",
                model=model_name, method=method))
        return self.sudo().create({
            "model_id": self.env["ir.model"]._get_id(model_name), "kind": "button",
            "button_type": "object", "technical": method, "name": method, "is_manual": True})

    @api.model
    def _catalog_lang(self):
        """El idioma que usa la mayoría: el texto del botón se guarda como lo ven."""
        self.env.cr.execute("""
            SELECT p.lang FROM res_users u JOIN res_partner p ON p.id = u.partner_id
              JOIN res_lang l ON l.code = p.lang AND l.active
             WHERE u.active AND NOT u.share AND u.id != 1 GROUP BY p.lang ORDER BY count(*) DESC LIMIT 1""")
        row = self.env.cr.fetchone()
        return row[0] if row else self.env.lang

    @api.model
    def _refresh_catalog(self):
        """Relee las pantallas en uso: módulos o cambios nuevos de Studio."""
        self = self.with_context(lang=self._catalog_lang())
        names = set(self.env["soles.access.screen"].sudo().search([]).mapped("model"))
        names |= set(self.env["soles.access.exception"].sudo().search([]).model_id.mapped("model"))
        for name in names:
            self.env["soles.access.owner"]._scan(name)
        # Todos los botones de Odoo, para poder elegirlos de una lista.
        self.env.cr.execute("""
            SELECT DISTINCT model FROM ir_ui_view
             WHERE type IN ('form', 'list', 'kanban') AND mode = 'primary' AND model IS NOT NULL""")
        names |= {row[0] for row in self.env.cr.fetchall()}
        for name in sorted(names):
            if name in self.env and not name.startswith("soles.access."):
                self._scan(name)
        self.env.registry.clear_cache()


class SolesAccessOwner(models.Model):
    _name = "soles.access.owner"
    _description = "Dato que dice de quién es el registro"
    _order = "model_id, is_direct desc, name"

    model_id = fields.Many2one("ir.model", "Pantalla", required=True, ondelete="cascade", index=True)
    path = fields.Char("Nombre técnico", required=True)
    name = fields.Char("Dato", required=True)
    is_direct = fields.Boolean()

    _sql_constraints = [("owner_uniq", "unique(model_id, path)", "El dato ya está en el catálogo.")]

    @api.model
    def _scan(self, model_name):
        """Usuarios que aparecen en el registro o en los documentos ligados a él.

        En un traslado, por ejemplo: «Responsable» y «Orden de venta › Vendedor».
        """
        if model_name not in self.env or not self.env[model_name]._auto \
                and not self.env[model_name]._table_query:
            return self.browse()
        found = {}

        def label(model, field):
            return field._description_string(self.env) or field.name

        for field in self.env[model_name]._fields.values():
            if not field.store or field.name == "write_uid" or not field.relational:
                continue
            if field.comodel_name == "res.users":
                if field.type in ("many2one", "many2many"):
                    found[field.name] = (label(model_name, field), True)
            elif field.type == "many2one" and field.comodel_name in self.env \
                    and field.comodel_name != "res.company":
                for inner in self.env[field.comodel_name]._fields.values():
                    if inner.type == "many2one" and inner.comodel_name == "res.users" \
                            and inner.store and inner.name not in ("create_uid", "write_uid"):
                        found[f"{field.name}.{inner.name}"] = (
                            f"{label(model_name, field)} › {label(field.comodel_name, inner)}", False)
        model = self.env["ir.model"]._get(model_name)
        known = {o.path: o for o in self.sudo().search([("model_id", "=", model.id)])}
        for path, (name, direct) in found.items():
            if path not in known:
                self.sudo().create(
                    {"model_id": model.id, "path": path, "name": name, "is_direct": direct})
            elif known[path].name != name:
                known[path].name = name
        return self.sudo().search([("model_id", "=", model.id)])
