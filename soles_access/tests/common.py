from unittest.mock import patch

from lxml import etree

from odoo import Command
from odoo.tests import new_test_user


class SolesCommon:
    @classmethod
    def _prepare(cls):
        env = cls.env
        # La bitácora de bloqueos abre otra transacción; en pruebas solo se registra.
        cls.blocked = []
        cls.startClassPatcher(patch.object(
            type(env["soles.access.log"]), "_add_blocked",
            lambda self, detail: cls.blocked.append(detail)))
        cls.all_sales = env.ref("sales_team.group_sale_salesman_all_leads")
        cls.role = env["soles.access.role"].create(
            {"name": "Prueba ventas", "group_ids": [Command.set(cls.all_sales.ids)]})
        wide = "base.group_user,sales_team.group_sale_manager,base.group_allow_export"
        cls.user = new_test_user(env, "soles_uno", password="soles_uno", groups=wide)
        cls.other = new_test_user(env, "soles_dos", password="soles_dos", groups=wide)
        cls.partner = env["res.partner"].create({"name": "Cliente prueba"})

    @classmethod
    def _model(cls, name):
        return cls.env["ir.model"]._get(name).id

    def _screen(self, model="sale.order", role=None, **values):
        return self.env["soles.access.screen"].create(
            {"role_id": (role or self.role).id, "model_id": self._model(model), **values})

    def _element(self, technical, model="sale.order", kind="button"):
        self.env["soles.access.element"]._scan(model)
        element = self.env["soles.access.element"].search(
            [("model", "=", model), ("technical", "=", technical), ("kind", "=", kind)])
        self.assertEqual(len(element), 1, technical)
        return element

    def _owner(self, path, model="sale.order"):
        self.env["soles.access.owner"]._scan(model)
        owner = self.env["soles.access.owner"].search([("model_id.model", "=", model), ("path", "=", path)])
        self.assertEqual(len(owner), 1, path)
        return owner

    def _buttons(self, screen, mode, *technical, kind="button"):
        screen.line_ids = [Command.create(
            {"element_id": self._element(t, screen.model, kind).id, "mode": mode}) for t in technical]

    def _view(self, view_type="form", model="sale.order", user=None):
        views = self.env[model].with_user(user or self.user).get_views(
            [(False, view_type)], {"toolbar": True})
        return views["views"][view_type], etree.fromstring(views["views"][view_type]["arch"])

    def _shown(self, technical, model="sale.order", user=None):
        arch = self._view("form", model, user)[1]
        return bool(arch.xpath(f"//button[@name='{technical}'][not(@invisible='True')]"))

    def _exception(self, user=None, **values):
        return self.env["soles.access.exception"].create(
            {"user_id": (user or self.user).id, "reason": "Prueba", **values})

    def _order(self, user):
        product = self.env["product.product"].create(
            {"name": "Panel", "is_storable": True, "invoice_policy": "order", "list_price": 10})
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        self.env["stock.quant"]._update_available_quantity(product, warehouse.lot_stock_id, 50)
        return self.env["sale.order"].create({
            "partner_id": self.partner.id, "user_id": user.id,
            "order_line": [Command.create({"product_id": product.id, "product_uom_qty": 2})]})
