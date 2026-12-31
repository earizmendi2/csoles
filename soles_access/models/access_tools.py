"""Cálculo de permisos efectivos. No depende de la sesión del usuario evaluado."""
from odoo import _, api, models
from odoo.exceptions import ValidationError

OPERATIONS = [("read", "Ver"), ("create", "Crear"), ("write", "Editar"), ("unlink", "Borrar")]
MODE = [("allow", "Permitir"), ("deny", "Bloquear")]


class SolesAccessTools(models.AbstractModel):
    _name = "soles.access.tools"
    _description = "Herramientas de cálculo de accesos"

    @api.model
    def _automatic_groups(self):
        """Grupos que Odoo o el propio usuario administran solos. Se eligen en Ajustes."""
        return self.env["res.groups"].sudo().search([("soles_automatic", "=", True)])

    @api.model
    def _is_system(self):
        return self.env.uid == api.SUPERUSER_ID or self.env.user.has_group("base.group_system")

    @api.model
    def _require_can_grant(self, groups):
        """Nadie puede dar un permiso que no tiene."""
        if self._is_system():
            return
        extra = self._closure(groups) - self.env.user.sudo().groups_id
        if extra:
            raise ValidationError(_(
                "No puedes dar permisos que tú no tienes: %s.",
                ", ".join(extra[:5].mapped("full_name"))))

    @api.model
    def _require_can_grant_access(self, model_name, operation):
        if not self._is_system() and not self.env[model_name].has_access(operation):
            raise ValidationError(_(
                "No puedes permitir «%(op)s» en «%(model)s» porque tú no lo tienes.",
                op=dict(OPERATIONS)[operation], model=self._model_label(model_name)))

    @api.model
    def _closure(self, groups):
        groups = groups.sudo()
        return groups | groups.trans_implied_ids

    @api.model
    def _access_map(self, groups):
        """{modelo: {'read', 'create', ...}} para un conjunto de grupos."""
        self.env["ir.model.access"].flush_model()
        self.env.cr.execute(
            """
            SELECT m.model, bool_or(a.perm_read), bool_or(a.perm_create),
                   bool_or(a.perm_write), bool_or(a.perm_unlink)
              FROM ir_model_access a
              JOIN ir_model m ON m.id = a.model_id
             WHERE a.active AND NOT m.transient
               AND (a.group_id IS NULL OR a.group_id = ANY(%s))
             GROUP BY m.model
            """,
            [groups.ids],
        )
        return {
            row[0]: {op for (op, _label), ok in zip(OPERATIONS, row[1:]) if ok}
            for row in self.env.cr.fetchall()
        }

    @api.model
    def _groups_expression_ok(self, expression, groups):
        """Evalúa el atributo groups="a.b,!c.d" de una vista."""
        positive, negative = [], []
        for token in (expression or "").split(","):
            token = token.strip()
            if token:
                (negative if token.startswith("!") else positive).append(token.lstrip("!"))

        def has(xmlid):
            group = self.env.ref(xmlid, raise_if_not_found=False)
            return bool(group) and group.id in groups.ids

        if any(has(x) for x in negative):
            return False
        return not positive or any(has(x) for x in positive)

    @api.model
    def _model_label(self, model_name):
        return self.env["ir.model"]._get(model_name).sudo().name or model_name
