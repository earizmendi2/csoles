from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestSolesAccess(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.Role = env["soles.access.role"]
        cls.job_sales = env["hr.job"].create({"name": "Vendedor prueba"})
        cls.job_wh = env["hr.job"].create({"name": "Almacén prueba"})
        cls.job_other = env["hr.job"].create({"name": "Puesto sin rol"})
        cls.sales = cls.Role.create({
            "name": "V", "job_ids": [Command.set(cls.job_sales.ids)],
            "group_ids": [Command.set((
                env.ref("sales_team.group_sale_salesman_all_leads")
                | env.ref("soles_access.group_stock_reader")).ids)]})
        op = env.ref("soles_access.operation_stock_validate")
        cls.warehouse = cls.Role.create({
            "name": "A", "job_ids": [Command.set(cls.job_wh.ids)],
            "group_ids": [Command.set(env.ref("stock.group_stock_user").ids)],
            "operation_ids": [Command.set(op.ids)]})
        cls.wide = "base.group_user,stock.group_stock_manager,sales_team.group_sale_manager," \
                   "account.group_account_manager,purchase.group_purchase_manager," \
                   "base.group_partner_manager"
        cls.user = new_test_user(env, "soles_test_vend", groups=cls.wide)
        cls.keeper = new_test_user(env, "soles_test_alma", groups=cls.wide)
        cls.free = new_test_user(env, "soles_test_libre", groups=cls.wide)
        cls.emp = env["hr.employee"].create(
            {"name": "Vend", "user_id": cls.user.id, "job_id": cls.job_sales.id})
        env["hr.employee"].create(
            {"name": "Alma", "user_id": cls.keeper.id, "job_id": cls.job_wh.id})
        cls.wh = env["stock.warehouse"].search([("company_id", "=", env.company.id)], limit=1)
        cls.product = env["product.product"].create({"name": "Panel", "is_storable": True})
        env["stock.quant"]._update_available_quantity(cls.product, cls.wh.lot_stock_id, 100)
        cls.partner = env["res.partner"].create({"name": "Cliente"})
        # La bitácora de bloqueos usa otra transacción; aquí solo se registra la llamada.
        cls.blocked = []
        cls.startClassPatcher(patch.object(
            type(env["soles.access.log"]), "_add_blocked",
            lambda self, detail: cls.blocked.append((self.env.uid, detail))))

    def _picking(self, state="assigned"):
        picking = self.env["stock.picking"].create({
            "picking_type_id": self.wh.out_type_id.id, "partner_id": self.partner.id,
            "location_id": self.wh.lot_stock_id.id,
            "location_dest_id": self.env.ref("stock.stock_location_customers").id,
            "move_ids": [Command.create({
                "name": "x", "product_id": self.product.id, "product_uom_qty": 1,
                "location_id": self.wh.lot_stock_id.id,
                "location_dest_id": self.env.ref("stock.stock_location_customers").id})]})
        if state == "assigned":
            picking.action_confirm()
            picking.action_assign()
        return picking

    def _groups(self, role):
        return self.env["soles.access.tools"]._closure(
            role.group_ids | self.env.ref("base.group_user"))

    def test_install_changes_nothing(self):
        self.assertFalse((self.user | self.keeper | self.free).filtered("soles_managed"))
        self.assertTrue(self.Role.search([("code", "=", "ventas")]))

    def test_assign_directly_is_exact_and_restorable(self):
        before = self.user.groups_id
        self.user.soles_role_id = self.sales
        automatic = self.env["soles.access.tools"]._automatic_groups()
        self.assertTrue(self.user.soles_managed)
        self.assertEqual(self.user.groups_id - automatic, self._groups(self.sales) - automatic)
        snap = self.env["soles.access.snapshot"].search([("user_id", "=", self.user.id)])
        self.assertEqual(snap.group_ids, before)
        snap.action_restore()
        self.assertEqual(self.user.groups_id, before)
        self.assertFalse(self.user.soles_role_id)

    def test_mass_assign_from_users_list(self):
        users = self.user | self.keeper | self.free
        users.write({"soles_role_id": self.sales.id})  # edición múltiple de la lista
        self.assertEqual(users.soles_role_id, self.sales)
        action = users.action_soles_assign()
        wizard = self.env[action["res_model"]].browse(action["res_id"])
        wizard.role_id = self.warehouse
        self.assertIn("A: 3", wizard.summary)
        wizard.action_apply()
        self.assertEqual(users.soles_role_id, self.warehouse)

    def test_assign_by_job(self):
        action = self.env["res.users"].action_soles_assign_by_job()
        wizard = self.env[action["res_model"]].browse(action["res_id"])
        self.assertIn(self.user, wizard.user_ids)
        self.assertNotIn(self.free, wizard.user_ids)
        wizard.user_ids = self.user | self.keeper | self.free
        wizard.action_apply()
        self.assertEqual(self.user.soles_role_id, self.sales)
        self.assertEqual(self.keeper.soles_role_id, self.warehouse)
        self.assertFalse(self.free.soles_managed)

    def test_assign_from_role(self):
        self.sales.user_ids = self.user | self.free
        self.assertEqual(self.free.soles_role_id, self.sales)
        self.assertEqual(self.sales.user_count, 2)
        self.sales.user_ids -= self.free
        self.assertEqual(self.free.soles_role_id.code, "basico")
        self.assertFalse(self.free.has_group("sales_team.group_sale_salesman"))
        extra = self.Role.create({
            "name": "Exp", "is_extra": True,
            "group_ids": [Command.set(self.env.ref("base.group_allow_export").ids)]})
        extra.user_ids = self.user
        self.assertEqual(self.user.soles_extra_ids, extra)
        self.assertTrue(self.user.has_group("base.group_allow_export"))
        self.user.soles_extra_ids = False
        self.assertFalse(self.user.has_group("base.group_allow_export"))

    def test_unmanaged_user_keeps_working(self):
        self._picking().with_user(self.free).button_validate()

    def test_seller_cannot_validate_in_any_state(self):
        self.user._soles_apply(self.sales)
        for state in ("draft", "assigned"):
            picking = self._picking(state)
            with self.assertRaises(UserError):
                picking.with_user(self.user).button_validate()
            with self.assertRaises(UserError):
                picking.with_user(self.user).sudo().button_validate()
        self.assertIn(self.user.id, [uid for uid, _detail in self.blocked])

    def test_seller_cannot_edit_done_move(self):
        self.user._soles_apply(self.sales)
        picking = self._picking()
        picking.button_validate()
        self.assertEqual(picking.state, "done")
        picking.is_locked = False
        with self.assertRaises(UserError):
            picking.move_line_ids.with_user(self.user).write({"quantity": 5})

    def test_warehouse_role_validates_only_its_warehouse(self):
        self.keeper._soles_apply(self.warehouse)
        picking = self._picking()
        picking.with_user(self.keeper).button_validate()
        self.assertEqual(picking.state, "done")
        other = self.env["stock.warehouse"].create({"name": "Otro", "code": "OTR"})
        self.keeper.soles_warehouse_ids = other
        with self.assertRaises(UserError):
            self._picking().with_user(self.keeper).button_validate()

    def test_seller_full_flow(self):
        self.user._soles_apply(self.sales)
        order = self.env["sale.order"].with_user(self.user).create({
            "partner_id": self.partner.id,
            "order_line": [Command.create({"product_id": self.product.id, "product_uom_qty": 2})]})
        order.action_confirm()
        self.assertEqual(order.state, "sale")
        self.assertTrue(order.picking_ids)
        # Abre los formularios completos con el usuario, como lo hace el navegador.
        for record in (order, order.picking_ids):
            spec = {}
            view = record.with_user(self.user).get_views([(False, "form")])
            for name in view["models"][record._name]["fields"]:
                field = record._fields[name]
                spec[name] = {"fields": {"display_name": {}}} if field.relational else {}
            record.with_user(self.user).web_read(spec)

    def test_manual_group_change_is_rejected_and_drift_fixed(self):
        self.user._soles_apply(self.sales)
        admin = self.env.ref("base.user_admin")
        manager = self.env.ref("stock.group_stock_manager")
        with self.assertRaises(UserError), self.cr.savepoint():
            self.user.with_user(admin).write({"groups_id": [Command.link(manager.id)]})
        self.user.invalidate_recordset()
        manager.write({"users": [Command.link(self.user.id)]})
        self.env["res.users"]._cron_soles_access()
        self.assertFalse(self.user.has_group("stock.group_stock_manager"))
        self.assertTrue(self.env["soles.access.log"].search_count(
            [("kind", "=", "drift"), ("user_id", "=", self.user.id)]))

    def test_job_change_switches_role(self):
        self.user._soles_apply(self.sales)
        self.emp.job_id = self.job_wh
        self.assertEqual(self.user._soles_enabled_roles(), self.warehouse)
        self.emp.job_id = self.job_other
        self.assertEqual(self.user._soles_enabled_roles().code, "basico")
        self.assertTrue(self.user.has_group("base.group_user"))
        self.assertFalse(self.user.has_group("stock.group_stock_user"))

    def test_temporary_role_expires(self):
        self.user._soles_apply(self.sales)
        today = fields.Date.today()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env["soles.access.assignment"].create({
                "user_id": self.user.id, "role_id": self.warehouse.id, "date_to": today})
        extra = self.env["soles.access.assignment"].create({
            "user_id": self.user.id, "role_id": self.warehouse.id, "date_to": today,
            "reason": "Suplencia"})
        self.assertTrue(self.user.has_group("stock.group_stock_user"))
        self._picking().with_user(self.user).button_validate()
        self.env.cr.execute(
            "UPDATE soles_access_assignment SET date_to=%s WHERE id=%s",
            [today - timedelta(days=1), extra.id])
        self.env.invalidate_all()
        self.env["res.users"]._cron_soles_access()
        self.assertFalse(self.user.has_group("stock.group_stock_user"))
        self.assertTrue(self.user.has_group("sales_team.group_sale_salesman"))

    def test_role_edit_reaches_users(self):
        self.user._soles_apply(self.sales)
        extra = self.env.ref("base.group_allow_export")
        self.sales.group_ids |= extra
        self.assertIn(extra, self.user.groups_id)
        self.sales.group_ids -= extra
        self.assertNotIn(extra, self.user.groups_id)

    def test_manager_cannot_escalate(self):
        manager = new_test_user(
            self.env, "soles_test_acc", groups="base.group_user,soles_access.group_access_manager")
        with self.assertRaises(ValidationError):
            self.Role.with_user(manager).create(
                {"name": "X", "group_ids": [Command.set(self.env.ref("base.group_system").ids)]})
        with self.assertRaises(AccessError):
            self.user.with_user(self.user).action_soles_assign()
        with self.assertRaises(AccessError):
            self.Role.with_user(self.user).search([])

    def test_manager_can_assign(self):
        manager = new_test_user(
            self.env, "soles_test_acc2", groups="base.group_user,soles_access.group_access_manager")
        action = self.sales.with_user(manager).action_assign()
        wizard = self.env[action["res_model"]].with_user(manager).browse(action["res_id"])
        wizard.user_ids = self.user
        wizard.action_apply()
        self.assertEqual(self.user.soles_role_id, self.sales)

    def test_last_admin_is_protected(self):
        admins = self.env["res.users"].search([
            ("groups_id", "in", self.env.ref("base.group_system").ids), ("share", "=", False)])
        with self.assertRaises(UserError):
            for admin in admins:
                admin._soles_apply(self.sales)

    def test_invoice_payment_purchase_cost_locks(self):
        role = self.Role.create({
            "name": "Conta", "group_ids": [Command.set((
                self.env.ref("account.group_account_manager")
                | self.env.ref("purchase.group_purchase_manager")
                | self.env.ref("stock.group_stock_manager")
                | self.env.ref("base.group_partner_manager")).ids)]})
        self.user._soles_apply(role)
        env = self.env(user=self.user)
        po = env["purchase.order"].create({
            "partner_id": self.partner.id, "order_line": [Command.create(
                {"product_id": self.product.id, "product_qty": 1, "price_unit": 1})]})
        with self.assertRaises(UserError):
            po.button_confirm()
        with self.assertRaises(UserError):
            env["product.product"].browse(self.product.id).standard_price = 9
        with self.assertRaises(UserError):
            env["product.template"].browse(self.product.product_tmpl_id.id).standard_price = 9
        with self.assertRaises(UserError):
            env["res.partner"].browse(self.partner.id).unlink()
        with self.assertRaises(UserError):
            env["res.partner.bank"].create({"acc_number": "1", "partner_id": self.partner.id})
        role.operation_ids = self.env["soles.access.operation"].search([])
        po.button_confirm()
        self.assertEqual(po.state, "purchase")

    def test_lock_modes(self):
        op = self.env.ref("soles_access.operation_stock_validate")
        op.mode = "all"
        with self.assertRaises(UserError):
            self._picking().with_user(self.free).button_validate()
        op.mode = "off"
        self.user._soles_apply(self.sales)
        self._picking().with_user(self.user).sudo().button_validate()

    def test_clean_template_and_new_user(self):
        self.env["res.config.settings"].create({}).action_soles_clean_template()
        template = self.env.ref("base.default_user")
        self.assertFalse(template.has_group("sales_team.group_sale_manager"))
        self.env["ir.config_parameter"].set_param("soles_access.auto_new_users", "True")
        user = self.env["res.users"].create({"name": "Nuevo", "login": "soles_test_nuevo"})
        self.env["hr.employee"].create(
            {"name": "Nuevo", "user_id": user.id, "job_id": self.job_sales.id})
        self.assertTrue(user.soles_managed)
        self.assertEqual(user._soles_enabled_roles(), self.sales)

    def test_missing_reads_detected(self):
        groups = self.env["soles.access.tools"]._closure(
            self.env.ref("sales_team.group_sale_salesman"))
        self.assertIsInstance(self.env["soles.access.tools"]._missing_reads(groups), dict)

    def test_usage_suggestions(self):
        self.user._soles_apply(self.sales)
        self.env["soles.access.suggestion"]._refresh()
        self.assertTrue(self.env["soles.access.suggestion"].search_count(
            [("role_id", "=", self.sales.id)]))

    def test_log_is_immutable(self):
        log = self.env["soles.access.log"]._add("config", "x")
        with self.assertRaises(UserError):
            log.detail = "y"
        with self.assertRaises(UserError):
            log.unlink()
