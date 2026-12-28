from datetime import timedelta

from odoo import fields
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
        msgs_before = env["mail.message"].search_count([("model", "=", "product.template"),
                                                         ("res_id", "in", (t1 | t2).ids)])
        wiz = env["soles.field.migration.wizard"].create({"target": "brand"})
        self.assertEqual(wiz.source, "product.template:x_studio_marca", "Propone el campo Studio conocido")
        self.assertIn("Growatt", wiz.preview)
        action = wiz.action_migrate()
        job = env["soles.field.migration.job"].browse(action["res_id"])
        self.assertEqual(job.state, "queued", "Queda en cola para segundo plano")
        job.run_now()
        self.assertEqual(job.state, "done")
        self.assertEqual(t1.soles_brand_id.name, "Growatt")
        self.assertEqual(t1.soles_brand_id, t2.soles_brand_id, "Mismo valor = misma marca")
        msgs_after = env["mail.message"].search_count([("model", "=", "product.template"),
                                                        ("res_id", "in", (t1 | t2).ids)])
        self.assertEqual(msgs_before, msgs_after, "La migración no escribe en el chatter de los productos")
        result = env["soles.field.migration.wizard"].api_migrate(
            "product_type", "x_studio_many2one_field_9no_1k2oe7g64", run_now=True)
        self.assertEqual(result["updated"], 1)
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
        groups = [env.ref("base.group_user").id, env.ref("soles_pricing.group_soles_discount_approver").id]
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


@tagged("post_install", "-at_install", "soles_pricing")
class TestSolesV13(TransactionCase):
    """v1.3: rojo antes de guardar, aprobadores dinámicos, equipos, tiempo límite y tiempos."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        categ = env.ref("product.product_category_all")
        cls.prod = env["product.template"].create({
            "name": "P13", "categ_id": categ.id, "soles_list_price": 100, "taxes_id": False}).product_variant_id
        cls.level = env["soles.customer.level"].create({"name": "L13", "rule_ids": [
            (0, 0, {"applies_on": "all", "discount_max": 5})]})
        cls.partner = env["res.partner"].create({"name": "C13", "is_company": True,
                                                 "soles_default_level_id": cls.level.id})
        base = env.ref("base.group_user")

        def user(login, extra=()):
            return env["res.users"].create({
                "name": login.title(), "login": login, "email": f"{login}@x.com",
                "groups_id": [(6, 0, [base.id, env.ref("sales_team.group_sale_salesman").id, *extra])]})
        appr = env.ref("soles_pricing.group_soles_discount_approver").id
        cls.seller = user("seller13")
        cls.leader = user("leader13", [appr])
        cls.a1, cls.a2, cls.a3 = user("a1_13", [appr]), user("a2_13", [appr]), user("a3_13", [appr])
        cls.boss = user("boss13", [appr])
        cls.sales_team = env["crm.team"].create({"name": "Equipo 13", "user_id": cls.leader.id})
        env["soles.approval.rule"].search([]).active = False
        cls.Rule = env["soles.approval.rule"]

    def _order(self, discount=8):
        so = self.env["sale.order"].with_user(self.seller).create({
            "partner_id": self.partner.id, "user_id": self.seller.id, "team_id": self.sales_team.id,
            "order_line": [(0, 0, {"product_id": self.prod.id, "discount": discount})]})
        return so.sudo()

    def _send(self, so):
        so.with_user(self.seller).api_request_approval("motivo")
        return so.soles_current_request_id

    def test_01_no_red_before_save(self):
        f = Form(self.env["sale.order"].with_user(self.seller))
        f.partner_id = self.partner
        with f.order_line.new() as line:
            line.product_id = self.prod
            line.discount = 5
            self.assertFalse(line.soles_out_of_range, "5% con tope 5% no debe marcarse en rojo antes de guardar")
            self.assertEqual(line.soles_range_display, "0% – 5%")
            line.discount = 6
            self.assertTrue(line.soles_out_of_range)

    def test_02_team_leader_then_fixed_person(self):
        self.Rule.create({"name": "Líder", "sequence": 1, "approver_type": "team_leader"})
        self.Rule.create({"name": "Jefe fijo", "sequence": 2, "approver_type": "users",
                          "approver_ids": [(6, 0, self.boss.ids)], "excess_from": 2})
        req = self._send(self._order(8))   # exceso 3 > 2 => dos pasos
        self.assertEqual(req.current_approver_ids, self.leader)
        req.with_user(self.leader).action_approve()
        self.assertEqual(req.current_approver_ids, self.boss)
        req.with_user(self.boss).action_approve()
        self.assertEqual(req.state, "approved")
        self.assertTrue(req.date_decided and req.duration_hours >= 0)

    def test_03_duplicate_approver_only_once(self):
        self.Rule.create({"name": "Paso 1", "sequence": 1, "approver_type": "team_leader"})
        self.Rule.create({"name": "Paso 2", "sequence": 2, "approver_type": "users",
                          "approver_ids": [(6, 0, self.leader.ids)]})
        req = self._send(self._order())
        req.with_user(self.leader).action_approve()
        self.assertEqual(req.state, "approved", "El líder ya aprobó; el paso 2 se omite")
        self.assertEqual(req.step_ids.sorted("sequence")[1].state, "skipped")

    def test_04_on_empty(self):
        self.Rule.create({"name": "Jefe", "sequence": 1, "approver_type": "manager", "on_empty": "skip"})
        self.Rule.create({"name": "Respaldo", "sequence": 2, "approver_type": "manager", "on_empty": "fallback",
                          "fallback_user_ids": [(6, 0, self.boss.ids)]})
        req = self._send(self._order())
        self.assertEqual(len(req.step_ids), 1, "El paso sin jefe y 'saltar' no se crea")
        self.assertEqual(req.current_approver_ids, self.boss)
        self.Rule.create({"name": "Bloquea", "sequence": 3, "approver_type": "manager", "on_empty": "block"})
        so = self._order()
        with self.assertRaises(UserError):
            so.with_user(self.seller).api_request_approval()

    def test_05_team_balanced_round_robin_and_availability(self):
        team = self.env["soles.approval.team"].create({
            "name": "Mesa", "leader_id": self.leader.id, "distribution": "balanced",
            "member_ids": [(0, 0, {"user_id": u.id}) for u in (self.a1, self.a2, self.a3)]})
        team.member_ids.filtered(lambda m: m.user_id == self.a3).with_user(self.a3).write({"available": False})
        self.Rule.create({"name": "Mesa", "approver_type": "approval_team", "approval_team_id": team.id})
        assigned = [self._send(self._order()).current_approver_ids for _i in range(4)]
        users = [u.login for u in assigned]
        self.assertNotIn("a3_13", users, "No disponible: no recibe")
        self.assertEqual(users.count("a1_13"), 2)
        self.assertEqual(users.count("a2_13"), 2, "Balanceado: misma carga")
        team.distribution = "all"
        req = self._send(self._order())
        self.assertEqual(req.current_approver_ids, self.a1 | self.a2)

    def test_06_reassign_and_timeouts(self):
        team = self.env["soles.approval.team"].create({
            "name": "Mesa2", "leader_id": self.leader.id,
            "member_ids": [(0, 0, {"user_id": u.id}) for u in (self.a1, self.a2)]})
        self.Rule.create({"name": "Mesa", "sequence": 1, "approver_type": "approval_team",
                          "approval_team_id": team.id, "timeout_hours": 2, "timeout_action": "reassign"})
        self.Rule.create({"name": "Jefe", "sequence": 2, "approver_type": "users",
                          "approver_ids": [(6, 0, self.boss.ids)], "timeout_hours": 1,
                          "timeout_action": "escalate"})
        req = self._send(self._order())
        first = req.current_approver_ids
        step = req.current_step_id
        self.assertTrue(step.deadline)
        # Reasignación manual por el líder
        self.assertTrue(req.with_user(self.leader).can_reassign)
        other = (self.a1 | self.a2) - first
        req.with_user(self.leader).api_reassign(other.ids, "vacaciones")
        self.assertEqual(req.current_approver_ids, other)
        self.assertEqual(step.reassign_count, 1)
        # Vence: reasigna automáticamente dentro del equipo
        step.deadline = "2000-01-01 00:00:00"
        self.env["soles.approval.request"]._cron_soles_approval_timeouts()
        self.assertTrue(step.timed_out)
        self.assertEqual(req.current_approver_ids, first)
        req.with_user(first).action_approve()
        # Paso 2 vence con 'escalar' pero es el último: recordatorio
        step2 = req.current_step_id
        step2.deadline = "2000-01-01 00:00:00"
        self.env["soles.approval.request"]._cron_soles_approval_timeouts()
        self.assertTrue(step2.timed_out)
        self.assertEqual(req.state, "pending")
        req.with_user(self.boss).action_approve()
        self.assertEqual(req.state, "approved")
        self.assertTrue(req.reassign_count >= 2 and req.timed_out)

    def test_07_working_hours_and_reports(self):
        engine = self.env["soles.pricing.engine"]
        icp = self.env["ir.config_parameter"].sudo()
        friday = fields.Datetime.from_string("2026-12-04 22:00:00")   # viernes 22:00 UTC
        monday = fields.Datetime.from_string("2026-12-07 16:00:00")
        cal, work = engine._soles_hours_between(friday, monday)
        self.assertAlmostEqual(cal, 66.0)
        self.assertLess(work, cal, "Las horas laborales excluyen fin de semana")
        icp.set_param("soles_pricing.time_basis", "working")
        deadline = engine._soles_deadline(friday, 4)
        self.assertGreater(deadline, friday + timedelta(hours=4), "En horas laborales el límite brinca el fin de semana")
        icp.set_param("soles_pricing.time_basis", "calendar")
        self.assertEqual(engine._soles_deadline(friday, 4), friday + timedelta(hours=4))
        self.Rule.create({"name": "Líder", "approver_type": "team_leader"})
        req = self._send(self._order())
        req.with_user(self.leader).action_reject("no")
        so = req.order_id
        so.order_line.with_user(self.seller).write({"discount": 7})
        req2 = self._send(so)
        self.assertEqual(req2.round_number, 2)
        req2.with_user(self.leader).action_approve()
        self.assertTrue(req2.cycle_hours >= 0 and req2.state == "approved")
        self.env.flush_all()
        rows = self.env["soles.approval.time.report"].search_read([("order_id", "=", so.id)], ["state", "round_number"])
        self.assertEqual(sorted(r["state"] for r in rows), ["approved", "rejected"])
        steps = self.env["soles.approval.step.time.report"].search([("order_id", "=", so.id)])
        self.assertEqual(steps.approver_id, self.leader)
        action = self.env["soles.approval.time.actions"].action_open("soles.approval.time.report")
        self.assertIn("duration_hours", action["context"]["pivot_measures"])


@tagged("post_install", "-at_install", "soles_pricing")
class TestReportsAccess(TransactionCase):

    def test_time_reports_open_for_admin_and_consulta(self):
        env = self.env
        consulta = env["res.users"].create({
            "name": "Consulta", "login": "consulta_r", "email": "c@r.com",
            "groups_id": [(6, 0, [env.ref("base.group_user").id,
                                  env.ref("soles_pricing.group_soles_pricing_user").id])]})
        for user in (env.ref("base.user_admin"), consulta):
            for xmlid in ("soles_pricing.server_action_soles_approval_time_report",
                          "soles_pricing.server_action_soles_approval_step_time_report"):
                action = env.ref(xmlid).with_user(user).run()
                self.assertEqual(action["type"], "ir.actions.act_window", f"{user.login} abre {xmlid}")


@tagged("post_install", "-at_install", "soles_pricing")
class TestSolesV14(TransactionCase):
    """v1.4: bloqueo de precio, permiso sin aprobación, aviso claro y avisos al vendedor."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        categ = env.ref("product.product_category_all")
        cls.prod = env["product.template"].create({
            "name": "P14", "categ_id": categ.id, "soles_list_price": 500, "taxes_id": False}).product_variant_id
        cls.level = env["soles.customer.level"].create({"name": "L14", "rule_ids": [
            (0, 0, {"applies_on": "all", "discount_max": 3})]})
        cls.partner = env["res.partner"].create({"name": "C14", "is_company": True,
                                                 "soles_default_level_id": cls.level.id})
        base = env.ref("base.group_user").id
        sales = env.ref("sales_team.group_sale_salesman").id
        appr = env.ref("soles_pricing.group_soles_discount_approver").id

        def user(login, groups):
            return env["res.users"].create({"name": login.title(), "login": login, "email": f"{login}@x.com",
                                            "notification_type": "email", "groups_id": [(6, 0, groups)]})
        cls.seller = user("seller14", [base, sales])
        cls.helper = user("helper14", [base, env.ref("sales_team.group_sale_salesman_all_leads").id])
        cls.approver = user("approver14", [base, appr])
        cls.boss = user("boss14", [base, sales])
        env.ref("soles_pricing.group_soles_price_override").users = [(4, cls.boss.id)]
        env["soles.approval.rule"].search([]).active = False
        env["soles.approval.rule"].create({"name": "Aprobador", "approver_ids": [(6, 0, cls.approver.ids)]})

    def _order(self, user, owner=None, **line):
        vals = {"product_id": self.prod.id, **line}
        return self.env["sale.order"].with_user(user).create({
            "partner_id": self.partner.id, "user_id": (owner or user).id, "order_line": [(0, 0, vals)]})

    def test_01_price_locked_for_sellers(self):
        so = self._order(self.seller)
        line = so.order_line
        self.assertTrue(line.with_user(self.seller).soles_price_locked)
        self.assertFalse(line.with_user(self.boss).soles_price_locked)
        with self.assertRaises(UserError):
            line.with_user(self.seller).write({"price_unit": 100})
        so2 = self._order(self.seller, price_unit=1, discount=3)
        self.assertEqual(so2.order_line.price_unit, 500, "En altas se corrige al precio oficial")
        self.assertFalse(so2.sudo().soles_requires_approval)

    def test_02_override_user_no_approval(self):
        so = self._order(self.boss, price_unit=100, discount=10)
        line = so.order_line
        self.assertEqual(line.price_unit, 100)
        self.assertEqual(line.soles_authorized_by_id, self.boss)
        self.assertFalse(so.soles_requires_approval)
        self.assertFalse(so.soles_request_ids)
        line.with_user(self.boss).write({"discount": 20})
        self.assertFalse(so.soles_requires_approval, "Sigue sin aprobación")
        self.env.flush_all()
        rep = self.env["soles.discount.report"].search([("order_id", "=", so.id)])
        self.assertTrue(rep.authorized and not rep.approved)

    def test_03_lock_disabled(self):
        self.env["ir.config_parameter"].sudo().set_param("soles_pricing.lock_price", "False")
        so = self._order(self.seller)
        so.order_line.with_user(self.seller).write({"price_unit": 400})
        self.assertTrue(so.sudo().soles_requires_approval, "Sin bloqueo, bajar el precio pide aprobación")

    def test_04_banner_and_seller_notifications(self):
        so = self._order(self.seller, discount=10).sudo()
        self.assertEqual(so.soles_out_count, 1)
        self.assertAlmostEqual(so.soles_worst_requested, 10.0)
        self.assertAlmostEqual(so.soles_worst_max, 3.0)
        self.assertAlmostEqual(so.soles_max_excess, 7.0)
        so.with_user(self.helper).api_request_approval("lo envía otro")
        req = so.soles_current_request_id
        req.with_user(self.approver).action_approve("ok")
        result_type = self.env.ref("soles_pricing.mail_activity_soles_discount_result")
        for u in (self.seller, self.helper):
            acts = so.activity_ids.filtered(lambda a: a.user_id == u and a.activity_type_id == result_type)
            self.assertFalse(acts, f"Sin actividad de reloj para {u.login}: solo mensaje directo")
            chat = self.env["discuss.channel"].search([
                ("channel_type", "=", "chat"),
                ("channel_member_ids.partner_id", "=", u.partner_id.id),
                ("channel_member_ids.partner_id", "=", self.approver.partner_id.id)])
            self.assertTrue(chat, f"Chat directo con {u.login}")
            self.assertIn(so.name, chat.message_ids[:1].body)
            self.assertIn("APROBADO", chat.message_ids[:1].body)


@tagged("post_install", "-at_install", "soles_pricing")
class TestSolesV15(TransactionCase):

    def test_manager_free_and_block_messages(self):
        env = self.env
        categ = env.ref("product.product_category_all")
        prod = env["product.template"].create({"name": "P15", "categ_id": categ.id, "soles_list_price": 100,
                                               "taxes_id": False}).product_variant_id
        level = env["soles.customer.level"].create({"name": "L15", "rule_ids": [
            (0, 0, {"applies_on": "all", "discount_max": 3})]})
        partner = env["res.partner"].create({"name": "C15", "is_company": True, "soles_default_level_id": level.id})
        base = env.ref("base.group_user").id
        mk = lambda login, groups: env["res.users"].create({  # noqa: E731
            "name": login.title(), "login": login, "email": f"{login}@x.com", "groups_id": [(6, 0, groups)]})
        manager = mk("mgr15", [base, env.ref("sales_team.group_sale_salesman_all_leads").id,
                               env.ref("soles_pricing.group_soles_pricing_manager").id])
        seller = mk("sel15", [base, env.ref("sales_team.group_sale_salesman").id])
        approver = mk("apr15", [base, env.ref("soles_pricing.group_soles_discount_approver").id])
        self.assertTrue(manager.has_group("soles_pricing.group_soles_price_override"))
        so = env["sale.order"].with_user(manager).create({"partner_id": partner.id, "user_id": manager.id,
            "order_line": [(0, 0, {"product_id": prod.id, "price_unit": 50, "discount": 30})]})
        self.assertFalse(so.soles_requires_approval)
        self.assertFalse(so.soles_request_ids, "El administrador no envía nada a aprobación")
        env["soles.approval.rule"].search([]).active = False
        env["soles.approval.rule"].create({"name": "A", "approver_ids": [(6, 0, approver.ids)]})
        so2 = env["sale.order"].with_user(seller).create({"partner_id": partner.id, "user_id": seller.id,
            "order_line": [(0, 0, {"product_id": prod.id, "discount": 10})]})
        so2.with_user(seller).api_request_approval()
        with self.assertRaisesRegex(UserError, "pendiente de aprobación con Apr15"):
            so2.with_user(seller).action_quotation_send()
        so2.sudo().soles_current_request_id.with_user(approver).action_reject("margen insuficiente")
        with self.assertRaisesRegex(UserError, "rechazado por Apr15.*margen insuficiente"):
            so2.with_user(seller).action_quotation_send()
        self.assertIn("margen insuficiente", so2.sudo().soles_last_decision)


@tagged("post_install", "-at_install", "soles_pricing")
class TestSolesV16(TransactionCase):

    def test_initial_level(self):
        env = self.env
        categ = env.ref("product.product_category_all")
        prod = env["product.template"].create({"name": "P16", "categ_id": categ.id, "soles_list_price": 100,
                                               "taxes_id": False}).product_variant_id
        bronze = env["soles.customer.level"].create({"name": "Bronze16", "rule_ids": [
            (0, 0, {"applies_on": "all", "discount_max": 5, "discount_web": 4})]})
        gold = env["soles.customer.level"].create({"name": "Gold16"})
        P = env["res.partner"].with_context(soles_skip_initial_level=True)
        company = P.create({"name": "Empresa16", "is_company": True})
        person = P.create({"name": "Persona16"})
        child = P.create({"name": "Contacto16", "parent_id": company.id})
        has_gold = P.create({"name": "Ya Gold16", "is_company": True, "soles_default_level_id": gold.id})
        # Empresas, solo sin nivel, sin eCommerce
        res = env["res.partner"].api_assign_initial_level("Bronze16", target="companies", only_without_level=True,
                                                          apply_web=False, run_now=True)
        self.assertEqual(env["soles.level.assignment.job"].browse(res["job_id"]).state, "done")
        self.assertEqual(company.soles_default_level_id, bronze)
        self.assertEqual(child.soles_default_level_id, bronze, "El contacto hereda de su empresa")
        self.assertFalse(person.soles_default_level_id, "Personas no incluidas")
        self.assertEqual(has_gold.soles_default_level_id, gold, "No se reemplaza a quien ya tenía nivel")
        engine = env["soles.pricing.engine"]
        self.assertEqual(engine.api_get_price(company.id, prod.id, channel="sale")[0]["level"], "Bronze16")
        web = engine.api_get_price(company.id, prod.id, channel="web")[0]
        self.assertEqual(web["net_price"], 100, "Sin nivel en eCommerce: precio de lista")
        # Ambos, reemplazando, con eCommerce y partner aprobado
        wiz = env["soles.initial.level.wizard"].create({"level_id": bronze.id, "target": "both",
                                                        "only_without_level": False, "apply_web": True,
                                                        "approve_ecommerce": True})
        self.assertGreaterEqual(wiz.count, 4)
        job = env["soles.level.assignment.job"].browse(wiz.action_assign()["res_id"])
        job.run_now()
        self.assertEqual(has_gold.soles_default_level_id, bronze)
        self.assertEqual(person.soles_default_level_id, bronze)
        self.assertTrue(person.soles_approved_partner and person.soles_web_level_enabled)
        self.assertEqual(engine.api_get_price(company.id, prod.id, channel="web")[0]["net_price"], 96)
        internal = env.ref("base.user_admin").partner_id
        self.assertNotEqual(internal.soles_default_level_id, bronze, "Nunca usuarios internos")
        # Clientes nuevos
        env["ir.config_parameter"].sudo().set_param("soles_pricing.new_partner_level_id", gold.id)
        new = env["res.partner"].create({"name": "Nuevo16", "is_company": True})
        self.assertEqual(new.soles_default_level_id, gold)
        new_child = env["res.partner"].create({"name": "Hijo16", "parent_id": new.id})
        self.assertEqual(new_child.commercial_partner_id.soles_default_level_id, gold)


@tagged("post_install", "-at_install", "soles_pricing")
class TestSolesV161(TransactionCase):

    def test_edit_exceptions_from_partner(self):
        env = self.env
        categ = env.ref("product.product_category_all")
        prod = env["product.template"].create({"name": "P161", "default_code": "P161", "categ_id": categ.id,
                                               "soles_list_price": 100, "taxes_id": False}).product_variant_id
        partner = env["res.partner"].create({"name": "C161", "is_company": True})
        res = env["soles.partner.exception"].api_create_exception({
            "partner_id": partner.id, "applies_on": "product", "product_ids": [(6, 0, prod.ids)],
            "exception_type": "percent", "discount": 5})
        exc = env["soles.partner.exception"].browse(res["id"])
        exc.date_assigned = "2020-01-01 00:00:00"
        with Form(partner) as f:
            with f.soles_exception_ids.edit(0) as line:
                line.discount = 8
        self.assertEqual(exc.discount, 8)
        self.assertGreater(exc.date_assigned, fields.Datetime.from_string("2025-01-01 00:00:00"),
                           "Cambiar el valor actualiza la fecha de asignación")
        self.assertEqual(env["soles.pricing.engine"].api_get_price(partner.id, prod.id)[0]["discount_default"], 8)
        with Form(partner) as f:
            with f.soles_exception_ids.new() as line:
                line.applies_on = "category"
                line.categ_id = categ
                line.discount = 3
        draft = partner.soles_exception_ids.filtered(lambda e: e.state == "draft")
        self.assertEqual(len(draft), 1, "La nueva queda en borrador visible en el cliente")
        action = draft.action_activate()
        self.assertEqual(action["res_model"], "soles.exception.conflict.wizard", "Choca con la del SKU")
