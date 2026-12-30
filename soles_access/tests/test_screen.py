from unittest.mock import patch

from lxml import etree

from odoo import Command, http
from odoo.exceptions import AccessError
from odoo.service.model import get_public_method
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged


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

    def _hide(self, screen, technical, kind="button", block=True):
        line = screen.line_ids.filtered(lambda l: l.technical == technical and l.kind == kind)
        self.assertEqual(len(line), 1, technical)
        line.write({"hidden": True, "block": block})
        return line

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

    def test_block_is_optional_and_only_external(self):
        line = self._hide(self._screen(), "action_confirm")
        self.user._soles_apply(self.role)
        orders = self.env["sale.order"].with_user(self.user)
        with self.assertRaises(AccessError):
            get_public_method(orders, "action_confirm")
        self.order.with_user(self.user).action_confirm()  # llamada interna
        self.assertEqual(self.order.state, "sale")
        line.block = False
        get_public_method(orders, "action_confirm")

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
        self._hide(self._screen(role=extra), "action_confirm")
        view, arch = self._view()
        self.assertTrue(view["toolbar"].get("print"))
        self.assertFalse(arch.xpath("//button[@name='action_confirm'][@invisible='True']"))

    def test_two_roles_keep_what_either_allows(self):
        other = self.env["soles.access.role"].create({"name": "Otro"})
        self._hide(self._screen(), "action_confirm")
        self.user._soles_apply(self.role)
        self.env["soles.access.assignment"].create({"user_id": self.user.id, "role_id": other.id})
        get_public_method(self.env["sale.order"].with_user(self.user), "action_confirm")

    def test_copy_and_refresh_keep_configuration(self):
        screen = self._screen(deny_print=True)
        self._hide(screen, "action_confirm")
        other = self.env["soles.access.role"].create({"name": "Copia"})
        self.env["soles.access.screen.copy"].create(
            {"screen_id": screen.id, "role_ids": [Command.set(other.ids)]}).action_copy()
        self.assertTrue(other.screen_ids.deny_print)
        self.assertEqual(
            other.screen_ids.line_ids.filtered("hidden").mapped("technical"), ["action_confirm"])
        count = len(screen.line_ids)
        screen.action_refresh()
        self.assertEqual(len(screen.line_ids), count)
        self.assertTrue(screen.line_ids.filtered("hidden"))

    def test_configure_from_the_screen(self):
        manager = new_test_user(
            self.env, "soles_test_scr_mgr", groups="base.group_user,soles_access.group_access_manager")
        action = self.env["soles.access.screen"].with_user(manager).action_open_config("sale.order")
        wizard = self.env[action["res_model"]].with_user(manager).with_context(
            **action["context"]).create({"role_id": self.role.id})
        opened = wizard.action_open()
        screen = self.env["soles.access.screen"].browse(opened["res_id"])
        self.assertEqual((screen.role_id, screen.model), (self.role, "sale.order"))
        self.assertTrue(screen.line_ids)
        self.assertEqual(wizard.action_open()["res_id"], screen.id)
        with self.assertRaises(AccessError):
            self.env["soles.access.screen"].with_user(self.user).action_open_config("sale.order")

    def test_form_with_fields_in_hidden_button(self):
        screen = self._screen()
        for line in screen.line_ids:
            line.hidden = True
        self.user._soles_apply(self.role)
        for view_type in ("form", "list", "kanban"):
            self._view(view_type)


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
