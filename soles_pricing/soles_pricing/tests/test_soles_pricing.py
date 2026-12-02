from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install", "soles_pricing")
class TestSolesPricing(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        root = env.ref("product.product_category_all")
        Cat = env["product.category"]
        cls.mod = Cat.create({"name": "Módulos T", "parent_id": root.id})
        cls.mono = Cat.create({"name": "Mono T", "parent_id": cls.mod.id})
        cls.inv = Cat.create({"name": "Inversores T", "parent_id": root.id})
        cls.bat = Cat.create({"name": "Baterías T", "parent_id": root.id})
        cls.bx = env["soles.brand"].create({"name": "MarcaX T"})
        cls.by = env["soles.brand"].create({"name": "MarcaY T"})

        def prod(code, categ, brand, price):
            tmpl = env["product.template"].create({
                "name": code, "default_code": code, "categ_id": categ.id, "type": "consu",
                "soles_brand_id": brand.id if brand else False, "soles_list_price": price, "taxes_id": False})
            return tmpl.product_variant_id
        cls.m1 = prod("TM1", cls.mono, cls.bx, 100)
        cls.m2 = prod("TM2", cls.mod, cls.by, 200)
        cls.inv1 = prod("TINV1", cls.inv, cls.bx, 1000)
        cls.bat1 = prod("TBAT1", cls.bat, None, 500)
        L = env["soles.customer.level"]
        cls.gold = L.create({"name": "Gold T", "code": "GOLDT", "rule_ids": [
            (0, 0, {"applies_on": "category", "categ_id": cls.mod.id, "discount_max": 10, "discount_web": 6}),
            (0, 0, {"applies_on": "brand", "brand_id": cls.bx.id, "discount_default": 2, "discount_max": 12}),
        ]})
        cls.silver = L.create({"name": "Silver T", "code": "SILVERT", "rule_ids": [
            (0, 0, {"applies_on": "category", "categ_id": cls.inv.id, "discount_default": 1, "discount_max": 3}),
        ]})
        cls.bronze = L.create({"name": "Bronze T", "code": "BRONZET", "rule_ids": [
            (0, 0, {"applies_on": "all", "discount_max": 1})]})
        cls.partner = env["res.partner"].create({"name": "Cliente T", "is_company": True})
        cls.partner.api_set_levels([
            {"category": cls.mod.id, "level": "GOLDT"},
            {"category": cls.inv.id, "level": "SILVERT"}], default_level="BRONZET")
        group_user = env.ref("base.group_user")
        cls.seller = env["res.users"].create({
            "name": "Vendedor T", "login": "vend_t", "email": "v@t.com",
            "groups_id": [(6, 0, [group_user.id, env.ref("sales_team.group_sale_salesman").id])]})
        approver_group = env.ref("soles_pricing.group_soles_discount_approver")
        cls.lider = env["res.users"].create({
            "name": "Líder T", "login": "lider_t", "email": "l@t.com",
            "groups_id": [(6, 0, [group_user.id, approver_group.id])]})
        cls.gerente = env["res.users"].create({
            "name": "Gerente T", "login": "ger_t", "email": "g@t.com",
            "groups_id": [(6, 0, [group_user.id, approver_group.id])]})
        R = env["soles.approval.rule"]
        R.search([]).active = False
        R.create({"name": "N1", "sequence": 1, "excess_from": 0, "approver_ids": [(6, 0, cls.lider.ids)]})
        R.create({"name": "N2", "sequence": 2, "excess_from": 1, "approver_ids": [(6, 0, cls.gerente.ids)]})

    def _price(self, product, channel="sale"):
        return self.env["soles.pricing.engine"].api_get_price(self.partner.id, [product.id], channel=channel)[0]

    def test_01_levels_by_category_and_specificity(self):
        self.assertTrue(self.partner.property_product_pricelist.soles_dynamic)
        self.assertEqual(self._price(self.m1)["discount_max"], 12, "Marca más particular que subcategoría")
        self.assertEqual(self._price(self.m2)["discount_max"], 10)
        self.assertEqual(self._price(self.inv1)["level"], "Silver T")
        self.assertEqual(self._price(self.bat1)["level"], "Bronze T")
        self.assertAlmostEqual(self._price(self.m2, "web")["net_price"], 188.0)

    def test_02_exceptions_and_conflicts(self):
        X = self.env["soles.partner.exception"]
        X.api_create_exception({"partner_id": self.partner.id, "applies_on": "product",
                                "product_ids": [(6, 0, self.inv1.ids)], "exception_type": "fixed",
                                "fixed_price": 900})
        res = X.api_create_exception({"partner_id": self.partner.id, "applies_on": "brand",
                                      "brand_id": self.bx.id, "exception_type": "percent",
                                      "discount": 12}, resolution="error")
        self.assertFalse(res["created"])
        self.assertEqual(res["conflicts"][0]["product_ids"], self.inv1.ids)
        res = X.api_create_exception({"partner_id": self.partner.id, "applies_on": "brand",
                                      "brand_id": self.bx.id, "exception_type": "percent",
                                      "discount": 12}, resolution="existing")
        self.assertIn(self.inv1, X.browse(res["id"]).excluded_product_ids)
        self.assertEqual(self._price(self.inv1)["base_price"], 900)
        self.assertEqual(self._price(self.m1)["source"], "exception_percent")
        e3 = X.create({"partner_id": self.partner.id, "applies_on": "category", "categ_id": self.mod.id,
                       "exception_type": "percent", "discount": 8})
        action = e3.action_activate()
        wizard = self.env["soles.exception.conflict.wizard"].browse(action["res_id"])
        wizard.action_apply()
        self.assertEqual(e3.state, "active")
        self.assertEqual(X.with_context(active_test=False).browse(res["id"]).state, "replaced")
        with self.assertRaises(ValidationError):
            X.create({"partner_id": self.partner.id, "applies_on": "brand", "brand_id": self.by.id,
                      "exception_type": "fixed", "fixed_price": 10})

    def test_03_quotation_approval_flow(self):
        so = self.env["sale.order"].with_user(self.seller).create({
            "partner_id": self.partner.id,
            "order_line": [(0, 0, {"product_id": self.m1.id, "product_uom_qty": 10}),
                           (0, 0, {"product_id": self.m2.id, "product_uom_qty": 5})]}).sudo()
        lines = {l.product_id: l for l in so.order_line}
        self.assertEqual(lines[self.m1].discount, 2)
        self.assertEqual(so.soles_approval_state, "none")
        lines[self.m2].with_user(self.seller).write({"discount": 12})
        self.assertTrue(so.soles_blocked)
        self.assertEqual(so.soles_approval_state, "pending")
        with self.assertRaises(UserError):
            so.with_user(self.seller).action_confirm()
        with self.assertRaises(UserError):
            so.with_user(self.seller).action_quotation_send()
        req = so.soles_current_request_id
        self.assertEqual(len(req.step_ids), 2)
        with self.assertRaises(AccessError):
            req.with_user(self.gerente).action_approve()
        req.with_user(self.lider).action_approve()
        req.with_user(self.gerente).action_approve()
        self.assertEqual(so.soles_approval_state, "approved")
        self.assertFalse(so.soles_blocked)
        lines[self.m2].with_user(self.seller).write({"discount": 13})
        self.assertTrue(so.soles_blocked)
        so.soles_current_request_id.with_user(self.lider).action_reject("No")
        self.assertEqual(so.soles_approval_state, "rejected")
        lines[self.m2].with_user(self.seller).write({"discount": 12})
        self.assertFalse(so.soles_blocked)
        so._recompute_prices()
        self.assertEqual(lines[self.m2].discount, 12)
        so.with_user(self.seller).action_confirm()
        self.assertTrue(all(so.order_line.mapped("soles_frozen")))

    def test_04_form_flow(self):
        f = Form(self.env["sale.order"])
        f.partner_id = self.partner
        with f.order_line.new() as line:
            line.product_id = self.m2
            self.assertEqual(line.price_unit, 200)
            line.discount = 7
            line.product_uom_qty = 8
            self.assertEqual(line.discount, 7)
            line.product_id = self.m1
            self.assertEqual(line.discount, 2)
        so = f.save()
        self.assertEqual(so.soles_approval_state, "none")
        self.assertFalse(so.soles_request_ids)
