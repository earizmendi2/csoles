from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install", "soles_pricing")
class TestHrManager(TransactionCase):

    def test_manager_levels(self):
        env = self.env
        base = env.ref("base.group_user").id
        sales = env.ref("sales_team.group_sale_salesman").id
        appr = env.ref("soles_pricing.group_soles_discount_approver").id

        def user(login, groups):
            return env["res.users"].create({"name": login, "login": login, "email": f"{login}@x.com",
                                            "groups_id": [(6, 0, groups)]})
        seller, boss, director = user("s_hr", [base, sales]), user("b_hr", [base, appr]), user("d_hr", [base, appr])
        e_dir = env["hr.employee"].create({"name": "Director", "user_id": director.id})
        e_boss = env["hr.employee"].create({"name": "Jefe", "user_id": boss.id, "parent_id": e_dir.id})
        env["hr.employee"].create({"name": "Vendedor", "user_id": seller.id, "parent_id": e_boss.id})
        Rule = env["soles.approval.rule"]
        Rule.search([]).active = False
        Rule.create({"name": "Jefe directo", "sequence": 1, "approver_type": "manager", "manager_levels": 1})
        Rule.create({"name": "Jefe del jefe", "sequence": 2, "approver_type": "manager", "manager_levels": 2})
        categ = env.ref("product.product_category_all")
        prod = env["product.template"].create({"name": "PH", "categ_id": categ.id, "soles_list_price": 100,
                                               "taxes_id": False}).product_variant_id
        level = env["soles.customer.level"].create({"name": "LH", "rule_ids": [(0, 0, {"applies_on": "all",
                                                                                     "discount_max": 5})]})
        partner = env["res.partner"].create({"name": "CH", "is_company": True, "soles_default_level_id": level.id})
        so = env["sale.order"].with_user(seller).create({
            "partner_id": partner.id, "user_id": seller.id,
            "order_line": [(0, 0, {"product_id": prod.id, "discount": 9})]})
        so.with_user(seller).api_request_approval()
        req = so.sudo().soles_current_request_id
        self.assertEqual(req.current_approver_ids, boss)
        req.with_user(boss).action_approve()
        self.assertEqual(req.current_approver_ids, director)
        req.with_user(director).action_approve()
        self.assertEqual(req.state, "approved")
