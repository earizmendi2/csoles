from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from .common import SolesCommon


@tagged("post_install", "-at_install")
class TestGroups(SolesCommon, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._prepare()
        cls.group = cls.env["res.groups"].create({
            "name": "Solo lectura hecho a mano", "users": [Command.set((cls.user | cls.other).ids)],
            "model_access": [Command.create({
                "name": "lee pedidos", "model_id": cls._model("sale.order"), "perm_read": True})]})
        cls.reviewed = cls.group.with_context(soles_group_review=True)

    def test_origin(self):
        self.assertTrue(self.group.soles_custom)
        sales = self.env.ref("sales_team.group_sale_manager")
        self.assertFalse(sales.soles_custom)
        self.assertEqual(sales.soles_origin, "sales_team")
        custom = self.env["res.groups"].search([("soles_custom", "=", True)])
        self.assertIn(self.group, custom)
        self.assertNotIn(sales, custom)
        self.env["ir.model.data"].create({
            "module": "__export__", "name": "g_prueba", "model": "res.groups", "res_id": self.group.id})
        self.group.invalidate_recordset()
        self.assertTrue(self.group.soles_custom)  # exportar un grupo no lo hace de un módulo

    def test_technical_groups_are_not_listed(self):
        self._screen("purchase.order", is_readonly=True)
        self.assertTrue(self.role.group_id.soles_technical)
        self.assertFalse(self.role.group_id.soles_custom)

    def test_overridden(self):
        self.assertIn(self.env.ref("sales_team.group_sale_salesman").full_name, self.group.soles_overridden)
        self.assertIn("2 de 2", self.group.soles_overridden)

    def test_usage(self):
        self.assertFalse(self.group.soles_usage)
        self.role.group_ids |= self.group
        self.env["ir.model.data"].create({
            "module": "__export__", "name": "g_uso", "model": "res.groups", "res_id": self.group.id})
        self.env["ir.actions.server"].create({
            "name": "Automatización de precio", "model_id": self._model("sale.order"), "state": "code",
            "code": "ok = env.user.has_group('__export__.g_uso')"})
        self.group.invalidate_recordset()
        self.assertIn("Automatización de precio", self.group.soles_usage)
        self.assertEqual(self.group.soles_role_ids, self.role)

    def test_clean_and_restore(self):
        access = self.group.model_access
        self.reviewed.write({
            "soles_all_access_ids": [Command.update(access.id, {"active": False})],
            "users": [Command.unlink(self.other.id)]})
        self.assertFalse(access.active)
        self.assertNotIn(self.other, self.group.users)
        backup = self.env["soles.access.group.backup"].search([("group_id", "=", self.group.id)], limit=1)
        backup.action_restore()
        self.assertTrue(access.active)
        self.assertIn(self.other, self.group.users)

    def test_only_custom_and_only_system(self):
        sales = self.env.ref("sales_team.group_sale_manager").with_context(soles_group_review=True)
        with self.assertRaises(UserError):
            sales.write({"users": [Command.unlink(self.user.id)]})
        manager = new_test_user(
            self.env, "soles_jefe3", groups="base.group_user,soles_access.group_access_manager")
        with self.assertRaises(AccessError):
            self.reviewed.with_user(manager).write({"users": [Command.unlink(self.user.id)]})
        self.group.with_user(manager).read(
            ["soles_overridden", "soles_usage", "soles_user_count", "soles_role_ids", "soles_all_access_ids"])

    def test_archive_only_when_unused(self):
        with self.assertRaises(UserError):
            self.group.action_soles_archive()
        action = self.group.action_soles_to_role()
        wizard = self.env[action["res_model"]].browse(action["res_id"])
        self.assertEqual(wizard.user_ids, self.user | self.other)
        wizard.role_id = self.role
        wizard.action_apply()
        self.assertFalse(self.group.users)
        self.group.action_soles_archive()
        self.assertTrue(self.group.soles_archived)
        self.assertFalse(self.group.model_access.filtered("active"))
