from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.service.model import get_public_method
from odoo.tests import Form, TransactionCase, new_test_user, tagged

from .common import SolesCommon


@tagged("post_install", "-at_install")
class TestRoles(SolesCommon, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._prepare()
        cls.manager = new_test_user(
            cls.env, "soles_jefe", groups="base.group_user,soles_access.group_access_manager")

    def test_role_replaces_permissions_and_keeps_a_backup(self):
        before = self.user.groups_id
        self.user.soles_role_id = self.role
        self.assertFalse(self.user.has_group("sales_team.group_sale_manager"))
        self.assertTrue(self.user.has_group("sales_team.group_sale_salesman_all_leads"))
        snapshot = self.env["soles.access.snapshot"].search([("user_id", "=", self.user.id)], limit=1)
        snapshot.action_restore()
        self.assertEqual(self.user.groups_id, before)
        self.assertFalse(self.user.soles_role_id)

    def test_one_role_and_mass_assignment(self):
        other = self.env["soles.access.role"].create({"name": "Otro"})
        self.role.user_ids = self.user | self.other
        self.assertEqual((self.user | self.other).soles_role_id, self.role)
        (self.user | self.other).write({"soles_role_id": other.id})
        self.assertFalse(self.role.user_ids)
        other.user_ids -= self.user
        self.assertEqual(self.user.soles_role_id.code, "basico")

    def test_assign_by_job(self):
        job = self.env["hr.job"].create({"name": "Vendedor de prueba"})
        self.role.job_ids = job
        self.env["hr.employee"].create({"name": "Uno", "user_id": self.user.id, "job_id": job.id})
        self.assertFalse(self.user.soles_role_id)  # sin rol, un cambio de puesto no hace nada
        action = self.env["res.users"].action_soles_assign_by_job()
        wizard = self.env[action["res_model"]].browse(action["res_id"])
        self.assertIn(self.user, wizard.user_ids)
        wizard.user_ids = self.user
        wizard.action_apply()
        self.assertEqual(self.user.soles_role_id, self.role)
        self.user.employee_id.job_id = self.env["hr.job"].create({"name": "Sin rol todavía"})
        self.assertEqual(self.user.soles_role_id.code, "basico")

    def test_inheritance(self):
        self.role.quick_print = "deny"
        self._buttons(self._screen(), "deny", "action_confirm")
        child = self.env["soles.access.role"].create({"name": "Precio B", "parent_id": self.role.id})
        self.user.soles_role_id = child
        profile = self.env["soles.access.profile"]
        self.assertTrue(self.user.has_group("sales_team.group_sale_salesman_all_leads"))
        self.assertFalse(profile.with_user(self.user)._can("print"))
        self.assertFalse(self._shown("action_confirm"))
        self._buttons(self._screen(role=child), "allow", "action_confirm")  # lo más específico manda
        self.assertTrue(self._shown("action_confirm"))
        self.role.group_ids = False  # un cambio en el rol base llega a quien lo hereda
        self.assertFalse(self.user.has_group("sales_team.group_sale_salesman_all_leads"))
        with self.assertRaises(ValidationError):
            self.role.parent_id = child

    def test_groups_outside_the_role_are_rejected_and_corrected(self):
        self.user.soles_role_id = self.role
        admin = self.env.ref("base.user_admin")
        extra = self.env.ref("sales_team.group_sale_manager")
        with self.assertRaises(UserError):
            self.user.with_user(admin).write({"groups_id": [Command.link(extra.id)]})
        extra.users = [Command.link(self.user.id)]
        self.env["res.users"]._cron_soles_access()
        self.assertNotIn(extra, self.user.groups_id)

    def test_nobody_grants_what_he_does_not_have(self):
        roles = self.env["soles.access.role"].with_user(self.manager)
        with self.assertRaises(ValidationError):
            roles.create({"name": "X", "group_ids": [Command.set(self.env.ref("base.group_system").ids)]})
        with self.assertRaises(ValidationError):
            self.role.with_user(self.manager).user_ids = self.user
        plain = roles.create({"name": "Plano"})
        with self.assertRaises(ValidationError):
            self.env["soles.access.screen"].with_user(self.manager).create({
                "role_id": plain.id, "model_id": self._model("ir.config_parameter"), "perm_write": "allow"})
        with self.assertRaises(UserError):
            self.env.ref("base.user_admin").with_user(self.manager).soles_role_id = plain
        self.other.with_user(self.manager).soles_role_id = plain
        self.assertEqual(self.other.soles_role_id, plain)
        with self.assertRaises(AccessError):
            self.other.with_user(self.other).read(["soles_role_id"])

    def test_automatic_groups_are_editable(self):
        group = self.env["res.groups"].create({"name": "Lo pone Odoo"})
        self.user.groups_id |= group
        self.user.soles_role_id = self.role
        self.assertNotIn(group, self.user.groups_id)
        group.soles_automatic = True
        group.users = [Command.link(self.user.id)]
        self.user._soles_sync()
        self.assertIn(group, self.user.groups_id)

    def test_full_module(self):
        """«Con acceso» abre el módulo completo, sin elegir niveles, y no regala Ajustes."""
        menu = self.env.ref("sale.sale_menu_root")
        menu.active = True
        copy = self.env["res.groups"].create({  # una copia recortada no cambia lo que es completo
            "name": "Solo lectura", "category_id": self.env.ref("base.module_category_sales_sales").id})
        role = self.env["soles.access.role"].create({"name": "Módulo", "module_ids": [
            Command.create({"menu_id": menu.id, "mode": "allow"}),
            Command.create({"menu_id": self.env.ref("stock.menu_stock_root").id, "mode": "allow"})]})
        self.user.soles_role_id = role
        for name in ("sales_team.group_sale_manager", "stock.group_stock_manager"):
            self.assertTrue(self.user.has_group(name), name)
        self.assertFalse(self.user.has_group("base.group_system") or self.user.has_group("base.group_erp_manager"))
        self.assertNotIn(copy, self.user.groups_id)
        menus = self.env["ir.ui.menu"].with_user(self.user)
        sub = self.env.ref("sale.menu_sale_quotations")
        self.assertIn(sub.id, menus.load_menus(False))
        # un submenú se oculta sin quitar el módulo
        role.module_ids = [Command.create({"menu_id": sub.id, "mode": "deny"})]
        self.assertNotIn(sub.id, menus.load_menus(False))
        self.assertIn(menu.id, menus.load_menus(False))
        with self.assertRaises(ValidationError):
            role.module_ids = [Command.create({"menu_id": self.env.ref("sale.menu_sale_order").id, "mode": "allow"})]
        child = self.env["soles.access.role"].create({"name": "Sin módulo", "parent_id": role.id, "module_ids": [
            Command.create({"menu_id": menu.id, "mode": "deny"})]})
        self.user.soles_role_id = child
        self.assertNotIn(menu.id, menus.load_menus(False))
        self.assertFalse(self.user.has_group("sales_team.group_sale_manager"))
        self.other.soles_role_id = role
        self.assertIn(menu.id, menus.with_user(self.other).load_menus(False))
        self._exception(target="module", menu_id=menu.id, mode="allow")
        self.assertIn(menu.id, menus.load_menus(False))

    def test_role_form(self):
        """La ficha del rol, como la llena un administrador de accesos."""
        menu = self.env.ref("stock.menu_stock_root")
        config = self.env.ref("stock.menu_stock_config_settings")
        self.user.soles_role_id = self.role
        confirm, cancel = self._element("action_confirm"), self._element("action_cancel")
        validate = self._element("button_validate", "stock.picking")
        with Form(self.role) as form:
            with form.root_module_ids.new() as line:
                line.menu_id = menu
                self.assertIn("Inventory", line.gives)
            form.hidden_menu_ids.add(config)
            for element in confirm | cancel | validate:
                form.blocked_element_ids.add(element)
        self.assertEqual(sorted(self.role.screen_ids.mapped("model")), ["sale.order", "stock.picking"])
        self.assertTrue(self.user.has_group("stock.group_stock_manager"))
        menus = self.env["ir.ui.menu"].with_user(self.user).load_menus(False)
        self.assertIn(menu.id, menus)
        self.assertNotIn(config.id, menus)
        self.assertFalse(self._shown("action_confirm") or self._shown("button_validate", "stock.picking"))
        logs = self.env["soles.access.log"].search_count([])
        with Form(self.role) as form:
            form.description = "Sin cambios de permisos"
        self.assertEqual(self.env["soles.access.log"].search_count([]), logs)
        with Form(self.role) as form:
            form.blocked_element_ids.remove(confirm.id)
            form.blocked_element_ids.remove(validate.id)
            form.allowed_element_ids.add(cancel)  # permitir y bloquear a la vez: queda lo último
            form.hidden_menu_ids.remove(config.id)
        self.assertEqual(self.role.allowed_element_ids, cancel)
        self.assertFalse(self.role.blocked_element_ids | self.role.screen_ids.filtered(
            lambda s: s.model == "stock.picking").line_ids.element_id)
        self.assertEqual(self.role.screen_ids.mapped("model"), ["sale.order"])
        self.assertTrue(self._shown("action_confirm"))
        # Como guarda el navegador un rol nuevo: manda también las listas vacías y las pantallas.
        new = self.env["soles.access.role"].web_save({
            "name": "Nuevo", "parent_id": self.role.id, "allowed_element_ids": [], "hidden_menu_ids": [Command.link(config.id)],
            "blocked_element_ids": [Command.link(confirm.id)], "screen_ids": [Command.create(
                {"model_id": self._model("stock.picking"), "is_readonly": True})]}, {})[0]["id"]
        new = self.env["soles.access.role"].browse(new)
        self.assertEqual((new.blocked_element_ids, new.hidden_menu_ids), (confirm, config))
        self.assertTrue(new.screen_ids.filtered(lambda s: s.model == "stock.picking").is_readonly)
        copy = self.role.copy()
        self.assertEqual(copy.root_module_ids.menu_id, menu)
        self.assertEqual(copy.allowed_element_ids, cancel)

    def test_exception_over_the_role(self):
        self._buttons(self._screen(), "deny", "action_confirm")
        (self.user | self.other).write({"soles_role_id": self.role.id})
        orders = self.env["sale.order"].with_user(self.user)
        with self.assertRaises(AccessError):
            get_public_method(orders, "action_confirm")
        exc = self._exception(target="element", model_id=self._model("sale.order"),
                              element_id=self._element("action_confirm").id, date_to=fields.Date.today())
        get_public_method(orders, "action_confirm")
        self.assertTrue(self._shown("action_confirm"))
        self.assertFalse(self._shown("action_confirm", user=self.other))
        exc.date_to = fields.Date.today() - timedelta(days=1)
        self.assertFalse(exc.is_current)
        self.assertFalse(self._shown("action_confirm"))

    def test_exception_expires_alone(self):
        exc = self._exception_after_role(date_to=fields.Date.today())
        self.assertTrue(self.user.has_group("sales_team.group_sale_manager"))
        self.env.cr.execute("UPDATE soles_access_exception SET date_to = %s WHERE id = %s",
                            (fields.Date.today() - timedelta(days=1), exc.id))
        exc.invalidate_recordset()
        self.env["res.users"]._cron_soles_access()
        self.assertFalse(exc.is_current)
        self.assertFalse(self.user.has_group("sales_team.group_sale_manager"))

    def _exception_after_role(self, **values):
        self.user.soles_role_id = self.role
        return self._exception(
            target="module", menu_id=self.env.ref("sale.sale_menu_root").id, mode="allow", **values)

    def test_exception_needs_reason_role_and_target(self):
        with self.assertRaises(ValidationError):
            self._exception(target="quick", quick="export")  # sin rol
        self.user.soles_role_id = self.role
        with self.assertRaises(ValidationError):
            self._exception(target="element", model_id=self._model("sale.order"))
        exc = self._exception(target="quick", quick="export")
        self.assertTrue(self.user.has_group("base.group_allow_export"))
        exc.action_end()
        self.assertFalse(self.user.has_group("base.group_allow_export"))

    def test_exception_gives_data_only_to_that_person(self):
        self.role.group_ids = False
        (self.user | self.other).write({"soles_role_id": self.role.id})
        exc = self._exception(target="operation", model_id=self._model("purchase.order"),
                              operation="read", mode="allow")
        purchases = self.env["purchase.order"]
        self.assertTrue(purchases.with_user(self.user).has_access("read"))
        self.assertFalse(purchases.with_user(self.user).has_access("write"))
        self.assertFalse(purchases.with_user(self.other).has_access("read"))
        exc.unlink()
        self.assertFalse(purchases.with_user(self.user).has_access("read"))
        self.assertFalse(self.user.soles_group_id)

    def test_release(self):
        self.user.soles_role_id = self.role
        groups = self.user.groups_id
        self.user.action_soles_release()
        self.assertFalse(self.user.soles_role_id)
        self.assertEqual(self.user.groups_id, groups)

    def test_copy_role(self):
        self._buttons(self._screen(quick_print="deny"), "deny", "action_confirm")
        copy = self.role.copy()
        self.assertEqual(copy.screen_ids.quick_print, "deny")
        self.assertEqual(copy.screen_ids.line_ids.technical, "action_confirm")

    def test_full_module_gives_only_its_application(self):
        """Un menú abierto también a otras aplicaciones no da permisos sobre ellas ni Ajustes."""
        Module = self.env["soles.access.module"]
        menu = self.env.ref("sale.sale_menu_root")
        manager = self.env.ref("sales_team.group_sale_manager")
        menu.groups_id = manager | self.env.ref("sales_team.group_sale_salesman") | self.env.ref(
            "stock.group_stock_user") | self.env.ref("stock.group_stock_manager") | self.env.ref(
            "account.group_account_manager") | self.env.ref("base.group_system")
        self.env.registry.clear_cache()
        self.assertEqual(Module._full_groups(menu), manager)
        locked = self.env["ir.ui.menu"].create({
            "name": "Solo sistema", "groups_id": [Command.set(self.env.ref("base.group_system").ids)]})
        self.assertFalse(Module._full_groups(locked))
        with self.assertRaises(ValidationError):
            self.role.module_ids = [Command.create({"menu_id": locked.id, "mode": "allow"})]
        system = self.env.ref("base.group_system")
        for root in self.env["ir.ui.menu"].with_context(**{"ir.ui.menu.full_list": True}).search(
                [("parent_id", "=", False)]):
            groups = Module._full_groups(root)
            self.assertNotIn(system, groups | groups.trans_implied_ids, root.name)
