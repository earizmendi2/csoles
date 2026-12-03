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
        self.assertEqual(so.soles_approval_state, "required", "Primero se pide confirmación al vendedor")
        self.assertFalse(so.soles_request_ids)
        action = so.with_user(self.seller).action_confirm()
        self.assertEqual(action["res_model"], "soles.approval.send.wizard", "Confirmar abre la confirmación")
        wizard = self.env["soles.approval.send.wizard"].browse(action["res_id"])
        self.assertIn("Líder T", wizard.summary)
        wizard.with_user(self.seller).write({"justification": "Proyecto grande"})
        wizard.with_user(self.seller).action_send()
        self.assertEqual(so.soles_approval_state, "pending")
        with self.assertRaises(UserError):
            so.with_user(self.seller).action_confirm()
        with self.assertRaises(UserError):
            so.with_user(self.seller).action_quotation_send()
        req = so.soles_current_request_id
        self.assertEqual(req.justification, "Proyecto grande")
        with self.assertRaises(AccessError):
            req.with_user(self.seller).action_approve()
        self.assertEqual(len(req.step_ids), 2)
        with self.assertRaises(AccessError):
            req.with_user(self.gerente).action_approve()
        req.with_user(self.lider).action_approve()
        req.with_user(self.gerente).action_approve()
        self.assertEqual(so.soles_approval_state, "approved")
        self.assertFalse(so.soles_blocked)
        lines[self.m2].with_user(self.seller).write({"discount": 13})
        self.assertTrue(so.soles_blocked)
        so.with_user(self.seller).api_request_approval("Otra vez")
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


@tagged("post_install", "-at_install", "soles_pricing")
class TestSolesPricingV11(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        root = env.ref("product.product_category_all")
        cls.inv = env["product.category"].create({"name": "Inversores V", "parent_id": root.id})
        cls.brand = env["soles.brand"].create({"name": "Huawei V"})
        cls.ptype = env["soles.product.type"].create({"name": "Microinversor V"})
        cls.prod = env["product.template"].create({
            "name": "MI-1", "default_code": "MI-1", "categ_id": cls.inv.id, "type": "consu",
            "soles_list_price": 100, "soles_brand_id": cls.brand.id,
            "soles_product_type_id": cls.ptype.id, "taxes_id": False}).product_variant_id
        cls.level = env["soles.customer.level"].create({"name": "Gold V", "rule_ids": [
            (0, 0, {"applies_on": "category", "categ_id": cls.inv.id, "discount_max": 5}),
            (0, 0, {"applies_on": "brand", "brand_id": cls.brand.id, "discount_max": 7}),
            (0, 0, {"applies_on": "product_type", "product_type_id": cls.ptype.id, "discount_max": 9}),
        ]})
        cls.partner = env["res.partner"].create({"name": "Cliente V", "is_company": True,
                                                 "soles_default_level_id": cls.level.id})

    def _max(self):
        return self.env["soles.pricing.engine"].api_get_price(self.partner.id, self.prod.id)[0]["discount_max"]

    def test_01_configurable_priorities(self):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("soles_pricing.priority_brand", 30)
        icp.set_param("soles_pricing.priority_product_type", 20)
        self.assertEqual(self._max(), 7, "Por defecto gana la marca")
        icp.set_param("soles_pricing.priority_product_type", 40)
        self.assertEqual(self._max(), 9, "Con prioridad mayor gana el tipo de producto")
        icp.set_param("soles_pricing.priority_category", 50)
        self.assertEqual(self._max(), 5, "Configurable: categoría por encima de todo")

    def test_02_exception_by_product_type(self):
        res = self.env["soles.partner.exception"].api_create_exception({
            "partner_id": self.partner.id, "applies_on": "product_type",
            "product_type_id": self.ptype.id, "exception_type": "percent", "discount": 11})
        self.assertTrue(res["created"])
        price = self.env["soles.pricing.engine"].api_get_price(self.partner.id, self.prod.id)[0]
        self.assertEqual(price["source"], "exception_percent")
        self.assertEqual(price["discount_default"], 11)

    def test_03_migrate_char_and_many2one_fields(self):
        env = self.env
        tmpl_model = env["ir.model"]._get("product.template")
        env["ir.model.fields"].create({"name": "x_studio_marca", "field_description": "Marca Studio",
                                       "model_id": tmpl_model.id, "ttype": "char"})
        x_model = env["ir.model"].create({"name": "Tipo Studio", "model": "x_tipo_studio"})
        env["ir.model.fields"].create({"name": "x_studio_many2one_field_9no_1k2oe7g64",
                                       "field_description": "Tipo Studio", "model_id": tmpl_model.id,
                                       "ttype": "many2one", "relation": "x_tipo_studio"})
        tipo = env["x_tipo_studio"].create({"x_name": "Batería litio"})
        t1 = env["product.template"].create({"name": "P1", "x_studio_marca": "Growatt",
                                             "x_studio_many2one_field_9no_1k2oe7g64": tipo.id})
        t2 = env["product.template"].create({"name": "P2", "x_studio_marca": "growatt "})
        wiz = env["soles.field.migration.wizard"].create({"target": "brand"})
        self.assertEqual(wiz.source_field_id.name, "x_studio_marca", "Propone el campo Studio conocido")
        wiz.action_migrate()
        self.assertEqual(t1.soles_brand_id.name, "Growatt")
        self.assertEqual(t1.soles_brand_id, t2.soles_brand_id, "Mismo valor = misma marca")
        result = env["soles.field.migration.wizard"].api_migrate(
            "product_type", "x_studio_many2one_field_9no_1k2oe7g64")
        self.assertIn("1", result)
        self.assertEqual(t1.soles_product_type_id.name, "Batería litio")

    def test_04_seller_notice_closes_on_open(self):
        env = self.env
        seller = env["res.users"].create({
            "name": "Vend V", "login": "vend_v", "email": "vv@x.com",
            "groups_id": [(6, 0, [env.ref("base.group_user").id, env.ref("sales_team.group_sale_salesman").id])]})
        so = env["sale.order"].create({"partner_id": self.partner.id, "user_id": seller.id})
        so.activity_schedule("soles_pricing.mail_activity_soles_discount_result", user_id=seller.id,
                             summary="Descuento aprobado")
        self.assertTrue(so.activity_ids)
        so.with_user(seller).web_read({"name": {}})
        self.assertFalse(so.activity_ids.filtered(lambda a: a.user_id == seller))

    def test_05_all_partners_get_pricelist(self):
        pricelist = self.env.ref("soles_pricing.pricelist_soles_dynamic")
        other = self.env["product.pricelist"].create({"name": "Otra", "sequence": 0})
        p = self.env["res.partner"].create({"name": "X", "property_product_pricelist": other.id})
        self.env["res.partner"]._soles_assign_pricelist_to_all()
        self.assertEqual(p.property_product_pricelist, pricelist)
        self.assertEqual(self.env["res.partner"].create({"name": "Y"}).property_product_pricelist, pricelist)


@tagged("post_install", "-at_install", "soles_pricing")
class TestSolesNoSelfApproval(TransactionCase):

    def test_manager_seller_cannot_approve_own(self):
        env = self.env
        categ = env.ref("product.product_category_all")
        prod = env["product.template"].create({"name": "SA", "categ_id": categ.id, "soles_list_price": 100,
                                               "taxes_id": False}).product_variant_id
        level = env["soles.customer.level"].create({"name": "Lvl SA", "rule_ids": [
            (0, 0, {"applies_on": "all", "discount_max": 5})]})
        partner = env["res.partner"].create({"name": "C SA", "is_company": True,
                                             "soles_default_level_id": level.id})
        groups = [env.ref("base.group_user").id, env.ref("soles_pricing.group_soles_pricing_manager").id]
        boss_seller = env["res.users"].create({"name": "Jefe vendedor", "login": "jefe_sa", "email": "j@sa.com",
                                               "groups_id": [(6, 0, groups)]})
        other = env["res.users"].create({"name": "Otro aprobador", "login": "otro_sa", "email": "o@sa.com",
                                         "groups_id": [(6, 0, groups)]})
        env["soles.approval.rule"].search([]).active = False
        env["soles.approval.rule"].create({"name": "Paso", "approver_ids": [(6, 0, (boss_seller | other).ids)]})
        so = env["sale.order"].with_user(boss_seller).create({
            "partner_id": partner.id, "user_id": boss_seller.id,
            "order_line": [(0, 0, {"product_id": prod.id, "discount": 9})]})
        so.with_user(boss_seller).api_request_approval()
        req = so.sudo().soles_current_request_id
        self.assertNotIn(boss_seller, req.step_ids.approver_ids, "El vendedor se excluye de los aprobadores")
        self.assertFalse(req.with_user(boss_seller).can_decide)
        with self.assertRaises(AccessError):
            req.with_user(boss_seller).action_approve()
        req.with_user(other).action_approve()
        self.assertEqual(so.sudo().soles_approval_state, "approved")
