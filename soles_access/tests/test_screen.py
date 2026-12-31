from unittest.mock import patch

from lxml import etree

from odoo import Command, http
from odoo.exceptions import AccessError
from odoo.service.model import get_public_method
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged


class ScreenCommon:
    @classmethod
    def _prepare(cls):
        env = cls.env
        groups = env.ref("sales_team.group_sale_salesman_all_leads") \
            | env.ref("soles_access.group_stock_reader")
        cls.role = env["soles.access.role"].create(
            {"name": "Pantallas", "group_ids": [Command.set(groups.ids)]})
        cls.user = new_test_user(
            env, "soles_test_screen", password="soles_test_screen",
            groups="base.group_user,sales_team.group_sale_manager,base.group_allow_export")
        cls.partner = env["res.partner"].create({"name": "Cliente pantalla"})
        cls.order = env["sale.order"].create({"partner_id": cls.partner.id})

    def _screen(self, model="sale.order", role=None, **values):
        return self.env["soles.access.screen"].create({
            "role_id": (role or self.role).id, "model_id": self.env["ir.model"]._get(model).id,
            **values})

    def _element(self, technical, kind="button", model="sale.order"):
        self.env["soles.access.element"]._scan(model)
        element = self.env["soles.access.element"].search([
            ("model", "=", model), ("technical", "=", technical), ("kind", "=", kind)])
        self.assertEqual(len(element), 1, technical)
        return element

    def _hide(self, screen, technical, kind="button"):
        screen.hide_element_ids |= self._element(technical, kind, screen.model)

    def _view(self, view_type="form", model="sale.order"):
        views = self.env[model].with_user(self.user).get_views(
            [(False, view_type)], {"toolbar": True})
        return views["views"][view_type], etree.fromstring(views["views"][view_type]["arch"])


@tagged("post_install", "-at_install")
class TestScreen(ScreenCommon, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._prepare()
        cls.startClassPatcher(cls._silence(cls.env))

    @staticmethod
    def _silence(env):
        return patch.object(
            type(env["soles.access.log"]), "_add_blocked", lambda self, detail: None)

    def test_not_managed_sees_everything(self):
        self._hide(self._screen(), "action_confirm")
        _view, arch = self._view()
        self.assertFalse(arch.xpath("//button[@name='action_confirm'][@invisible='True']"))
        get_public_method(self.env["sale.order"].with_user(self.user), "action_confirm")

    def test_hide_every_button_of_a_method(self):
        screen = self._screen("stock.picking")
        self._hide(screen, "button_validate")
        self.user._soles_apply(self.role)
        self.role.group_ids |= self.env.ref("stock.group_stock_user")
        _view, arch = self._view(model="stock.picking")
        buttons = arch.xpath("//button[@name='button_validate']")
        self.assertGreater(len(buttons), 1)
        self.assertEqual({b.get("invisible") for b in buttons}, {"True"})

    def test_blocked_outside_but_not_inside(self):
        self._hide(self._screen(), "action_confirm")
        self.user._soles_apply(self.role)
        with self.assertRaises(AccessError):
            get_public_method(self.env["sale.order"].with_user(self.user), "action_confirm")
        self.order.with_user(self.user).action_confirm()  # llamada interna
        self.assertEqual(self.order.state, "sale")

    def test_actions_and_reports(self):
        report = self.env.ref("sale.action_report_saleorder")
        action = self.env["ir.actions.server"].create({
            "name": "Prueba", "model_id": self.env["ir.model"]._get("sale.order").id,
            "binding_model_id": self.env["ir.model"]._get("sale.order").id,
            "state": "code", "code": "True"})
        screen = self._screen()
        self._hide(screen, str(report.id), "report")
        self._hide(screen, str(action.id), "action")
        self.user._soles_apply(self.role)
        view, _arch = self._view()
        ids = [a["id"] for key in ("print", "action") for a in view["toolbar"].get(key, [])]
        self.assertNotIn(report.id, ids)
        self.assertNotIn(action.id, ids)
        with self.assertRaises(AccessError):
            action.with_user(self.user).with_context(
                active_model="sale.order", active_id=self.order.id).run()
        action.with_user(self.user).sudo().run()  # así corren las automatizaciones

    def test_general_switches(self):
        self.role.write({"can_print": False, "can_actions": False, "can_duplicate": False})
        self.user._soles_apply(self.role)
        view, arch = self._view()
        self.assertFalse(view["toolbar"].get("print"))
        self.assertFalse(view["toolbar"].get("action"))
        self.assertEqual(arch.get("duplicate"), "0")
        self.assertEqual(arch.get("soles_no_archive"), "1")
        orders = self.env["sale.order"].with_user(self.user)
        for method in ("copy", "action_archive", "toggle_active"):
            with self.assertRaises(AccessError):
                get_public_method(orders, method)
        self.order.with_user(self.user).copy()

    def test_import(self):
        self.user._soles_apply(self.role)
        _view, arch = self._view("list", "res.partner")
        self.assertEqual(arch.get("import"), "0")
        partners = self.env["res.partner"].with_user(self.user)
        with self.assertRaises(AccessError):
            partners.load(["name"], [["Importado"]])
        wizard = self.env["base_import.import"].with_user(self.user).create({
            "res_model": "res.partner", "file": b"name\nImportado\n", "file_type": "text/csv",
            "file_name": "x.csv"})
        options = {"quoting": '"', "separator": ",", "has_headers": True, "encoding": "utf-8"}
        with self.assertRaises(AccessError):
            wizard.execute_import(["name"], ["name"], options)
        self.role.can_import = True
        self.assertTrue(partners.load(["name"], [["Importado"]])["ids"])

    def test_export_by_screen(self):
        self.role.can_export = True
        self.assertIn(self.env.ref("base.group_allow_export"), self.role.group_ids)
        self._screen(deny_export=True)
        self.user._soles_apply(self.role)
        self.partner.with_user(self.user).export_data(["name"])
        with self.assertRaises(AccessError):
            self.order.with_user(self.user).export_data(["name"])
        _view, arch = self._view("list")
        self.assertEqual(arch.get("export_xlsx"), "0")
        self.role.can_export = False
        self.assertFalse(self.user.has_group("base.group_allow_export"))

    def test_extra_only_adds(self):
        extra = self.env["soles.access.role"].create({"name": "Extra", "is_extra": True})
        self.assertFalse(extra.can_print)
        self._hide(self._screen(), "action_confirm")
        self.role.can_print = False
        self.user._soles_apply(self.role)
        self.env["soles.access.assignment"].create({"user_id": self.user.id, "role_id": extra.id})
        view, arch = self._view()
        self.assertFalse(view["toolbar"].get("print"))
        self.assertTrue(arch.xpath("//button[@name='action_confirm'][@invisible='True']"))
        extra.can_print = True
        self._screen(role=extra).allow_element_ids = self._element("action_confirm")
        view, arch = self._view()
        self.assertTrue(view["toolbar"].get("print"))
        self.assertFalse(arch.xpath("//button[@name='action_confirm'][@invisible='True']"))

    def test_two_roles_keep_what_either_allows(self):
        other = self.env["soles.access.role"].create({"name": "Otro"})
        self._hide(self._screen(), "action_confirm")
        self.user._soles_apply(self.role)
        self.env["soles.access.assignment"].create({"user_id": self.user.id, "role_id": other.id})
        get_public_method(self.env["sale.order"].with_user(self.user), "action_confirm")

    def test_copy_configuration(self):
        screen = self._screen(deny_print=True)
        self._hide(screen, "action_confirm")
        other = self.env["soles.access.role"].create({"name": "Copia"})
        self.env["soles.access.screen.copy"].create(
            {"screen_id": screen.id, "role_ids": [Command.set(other.ids)]}).action_copy()
        self.assertTrue(other.screen_ids.deny_print)
        self.assertEqual(other.screen_ids.hide_element_ids.technical, "action_confirm")

    def test_catalog_is_dynamic(self):
        """Un botón nuevo, como los de Studio, aparece solo en la lista al elegir la pantalla."""
        self.env["ir.ui.view"].create({
            "name": "prueba", "model": "sale.order", "type": "form", "mode": "extension",
            "inherit_id": self.env.ref("sale.view_order_form").id,
            "arch": """<header position="inside">
                <button name="action_lock" type="object" string="Botón de Studio"/></header>"""})
        form = Form(self.env["soles.access.screen"].with_context(default_role_id=self.role.id),
                    "soles_access.view_access_screen_form")
        form.model_id = self.env["ir.model"]._get("sale.order")
        self.assertIn("Botón de Studio", self._element("action_lock").name)

    def _delivery_for_seller(self):
        product = self.env["product.product"].create({"name": "Panel", "is_storable": True})
        warehouse = self.env["stock.warehouse"].search(
            [("company_id", "=", self.env.company.id)], limit=1)
        self.env["stock.quant"]._update_available_quantity(product, warehouse.lot_stock_id, 50)
        order = self.env["sale.order"].with_user(self.user).create({
            "partner_id": self.partner.id, "user_id": self.user.id,
            "order_line": [Command.create({"product_id": product.id, "product_uom_qty": 2})]})
        order.action_confirm()
        return order, order.picking_ids

    def test_seller_opens_the_delivery_of_his_order_and_can_do_nothing(self):
        # Sin el grupo de consulta: el rol da la lectura por sí solo.
        self.role.group_ids = self.env.ref("sales_team.group_sale_salesman_all_leads")
        self._screen("stock.picking", mode="readonly")
        self.user._soles_apply(self.role)
        delivery = "//button[@name='action_view_delivery']"
        self.assertFalse(self._view()[1].xpath(delivery))  # Odoo lo reserva a Inventario
        self._screen(allow_element_ids=[
            Command.set(self._element("action_view_delivery").ids)])
        self.assertTrue(self._view()[1].xpath(delivery))
        order, picking = self._delivery_for_seller()
        self.assertEqual(len(picking), 1)
        get_public_method(order, "action_view_delivery")
        self.assertEqual(order.action_view_delivery()["res_id"], picking.id)
        picking = picking.with_user(self.user)
        views = picking.get_views([(False, "form")], {"toolbar": True})
        spec = {}
        for name in views["models"]["stock.picking"]["fields"]:
            field = picking._fields[name]
            spec[name] = {"fields": {"display_name": {}}} if field.relational else {}
        self.assertTrue(picking.web_read(spec)[0]["move_ids_without_package"])
        self.assertFalse(views["views"]["form"]["toolbar"].get("action"))
        arch = etree.fromstring(views["views"]["form"]["arch"])
        self.assertEqual((arch.get("edit"), arch.get("create"), arch.get("delete")), ("0", "0", "0"))
        active = [b.get("name") for b in arch.iter("button") if b.get("invisible") != "True"
                  and "oe_stat_button" not in (b.get("class") or "")]
        self.assertFalse(active)
        for method in ("button_validate", "action_cancel", "do_unreserve", "write", "web_save",
                       "unlink", "action_assign"):
            with self.assertRaises(AccessError, msg=method):
                get_public_method(picking, method)
        for model in ("stock.move", "stock.move.line"):
            if model in self.env["soles.access.screen"]._profile(self.user)["screens"]:
                with self.assertRaises(AccessError):
                    get_public_method(self.env[model].with_user(self.user), "write")
        self.assertIn("stock.move", self.env["soles.access.screen"]._profile(self.user)["screens"])

    def test_allow_one_button_in_readonly(self):
        screen = self._screen("stock.picking", mode="readonly")
        self.user._soles_apply(self.role)
        _view, arch = self._view(model="stock.picking")
        self.assertFalse(arch.xpath("//button[@name='button_validate'][not(@invisible='True')]"))
        screen.allow_element_ids = self._element("button_validate", model="stock.picking")
        _view, arch = self._view(model="stock.picking")
        # Odoo lo reserva a Inventario / Usuario; el rol lo permite de todos modos.
        self.assertTrue(arch.xpath("//button[@name='button_validate'][not(@invisible='True')]"))
        get_public_method(self.env["stock.picking"].with_user(self.user), "button_validate")
        self.env["soles.access.operation"].with_user(self.user)._check("stock_validate")

    def test_read_access_follows_the_role(self):
        self.role.group_ids = self.env.ref("base.group_user")
        self.user._soles_apply(self.role)
        self.assertFalse(self.env["purchase.order"].with_user(self.user).has_access("read"))
        screen = self._screen("purchase.order", mode="readonly")
        self.assertTrue(self.env["purchase.order"].with_user(self.user).has_access("read"))
        self.assertFalse(self.env["purchase.order"].with_user(self.user).has_access("write"))
        self.assertTrue(self.role.group_id)
        screen.unlink()
        self.assertFalse(self.env["purchase.order"].with_user(self.user).has_access("read"))

    def test_hidden_relations_do_not_leak(self):
        """Lo que la vista pide sin mostrar se abre vacío, no con datos."""
        self.role.group_ids = self.env.ref("base.group_user")
        self._screen("res.partner", mode="readonly")
        self.user._soles_apply(self.role)
        shown = self.env["soles.access.screen"]._visible_relations("res.partner")[0]
        for model in [m for m, visible in shown.items() if not visible]:
            records = self.env[model].with_user(self.user)
            if records.has_access("read") and not self.user._soles_reads_elsewhere(model):
                self.assertFalse(records.search_count([]), model)

    def test_configuring_every_button(self):
        screen = self._screen()
        screen.hide_element_ids = self.env["soles.access.element"]._scan("sale.order")
        self.user._soles_apply(self.role)
        for view_type in ("form", "list", "kanban"):
            self._view(view_type)

    def test_configure_from_the_screen(self):
        manager = new_test_user(
            self.env, "soles_test_scr_mgr", groups="base.group_user,soles_access.group_access_manager")
        action = self.env["soles.access.screen"].with_user(manager).action_open_config("sale.order")
        wizard = self.env[action["res_model"]].with_user(manager).with_context(
            **action["context"]).create({"role_id": self.role.id})
        opened = wizard.action_open()
        screen = self.env["soles.access.screen"].browse(opened["res_id"])
        self.assertEqual((screen.role_id, screen.model), (self.role, "sale.order"))
        self.assertEqual(wizard.action_open()["res_id"], screen.id)
        with self.assertRaises(AccessError):
            self.env["soles.access.screen"].with_user(self.user).action_open_config("sale.order")


@tagged("post_install", "-at_install")
class TestScreenHttp(ScreenCommon, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._prepare()
        # La bitácora abre otra transacción y se traba con el cursor único de las pruebas.
        cls.startClassPatcher(TestScreen._silence(cls.env))

    def test_print_and_pivot_routes(self):
        report = self.env.ref("sale.action_report_saleorder")
        url = f"/report/html/{report.report_name}/{self.order.id}"
        self.authenticate("soles_test_screen", "soles_test_screen")
        data = {"csrf_token": http.Request.csrf_token(self), "data": (
            '{"title": "x", "model": "sale.report", "col_group_headers": [], "measure_headers": [], '
            '"origin_headers": [], "rows": [], "measure_count": 0, "origin_count": 0}')}
        self.assertEqual(self.url_open(url).status_code, 200)
        self.assertEqual(self.url_open("/web/pivot/export_xlsx", data=data).status_code, 200)
        self.role.can_print = False
        self.user._soles_apply(self.role)
        for blocked in (self.url_open(url), self.url_open("/web/pivot/export_xlsx", data=data)):
            self.assertEqual(blocked.status_code, 403)
            self.assertIn("Tu rol no permite", blocked.text)
