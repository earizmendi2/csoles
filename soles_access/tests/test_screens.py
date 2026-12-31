from odoo import Command, http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.service.model import get_public_method
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged

from .common import SolesCommon


@tagged("post_install", "-at_install")
class TestScreens(SolesCommon, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._prepare()

    def _rpc_denied(self, records, *methods):
        for method in methods:
            with self.assertRaises(AccessError, msg=method):
                get_public_method(records, method)

    def _read_form(self, record):
        """Lee lo mismo que el navegador al abrir el formulario."""
        views = record.get_views([(False, "form")], {"toolbar": True})
        spec = {}
        for name in views["models"][record._name]["fields"]:
            spec[name] = {"fields": {"display_name": {}}} if record._fields[name].relational else {}
        return record.web_read(spec)[0], views["views"]["form"]

    def test_without_role_nothing_changes(self):
        self._buttons(self._screen(perm_write="deny"), "deny", "action_confirm")
        self.assertTrue(self._shown("action_confirm"))
        get_public_method(self.env["sale.order"].with_user(self.user), "action_confirm")

    def test_soles_sales_example(self):
        """Ventas: pedido sin confirmar, entrega de consulta y factura solo en borrador."""
        order = self._screen()
        self._buttons(order, "allow", "action_view_delivery")
        self._buttons(order, "deny", "action_confirm", "action_cancel", "action_unlock")
        picking_screen = self._screen("stock.picking", is_readonly=True, quick_print="deny")
        invoice = self._screen("account.move", perm_read="allow", perm_create="allow",
                               perm_write="deny", perm_unlink="deny")
        self._buttons(invoice, "deny", "action_post", "button_cancel", "action_register_payment",
                      "button_draft")
        self.assertEqual(picking_screen.perm_read, "allow")
        self.user.soles_role_id = self.role
        self.assertFalse(self.user.has_group("stock.group_stock_user"))
        self.assertFalse(self.user.has_group("account.group_account_invoice"))
        # Pedido
        sale = self._order(self.user)
        own = sale.with_user(self.user)
        self.assertTrue(self._shown("action_view_delivery"))
        for name in ("action_confirm", "action_cancel", "action_unlock"):
            self.assertFalse(self._shown(name), name)
        self._rpc_denied(own, "action_confirm", "action_cancel", "action_unlock")
        own.web_save({"note": "Editar sí puede"}, {})
        sale.action_confirm()
        # Entrega: la abre desde el pedido y ahí no puede hacer nada
        picking = self.env["stock.picking"].with_user(self.user).browse(own.action_view_delivery()["res_id"])
        values, form = self._read_form(picking)
        self.assertTrue(values["move_ids_without_package"])
        self.assertFalse(form["toolbar"].get("print"))
        self._rpc_denied(picking, "button_validate", "action_cancel", "do_print_picking", "write",
                         "web_save", "create", "unlink", "copy", "action_assign")
        self._rpc_denied(self.env["stock.move"].with_user(self.user), "write", "web_save")
        # Factura: desde el pedido, solo en borrador
        wizard = self.env["sale.advance.payment.inv"].with_user(self.user).with_context(
            active_model="sale.order", active_ids=own.ids, active_id=own.id).create(
            {"advance_payment_method": "delivered"})
        wizard.create_invoices()
        move = own.invoice_ids
        self.assertEqual(move.state, "draft")
        values, form = self._read_form(move)
        self.assertTrue(values["invoice_line_ids"])
        self._rpc_denied(move, "action_post", "button_cancel", "action_register_payment", "write", "unlink")
        with self.assertRaises(AccessError):
            move.web_save({"ref": "x"}, {})
        for name in ("action_post", "button_cancel", "action_register_payment"):
            self.assertFalse(self._shown(name, "account.move"), name)
        # y también una nueva, sin entrar a Contabilidad
        new = self.env["account.move"].with_user(self.user).with_context(default_move_type="out_invoice")
        new_id = new.web_save({
            "partner_id": self.partner.id, "move_type": "out_invoice",
            "invoice_line_ids": [Command.create({"name": "Panel", "quantity": 1, "price_unit": 10})]}, {})[0]["id"]
        self.assertEqual(self.env["account.move"].browse(new_id).state, "draft")
        with self.assertRaises(AccessError):
            self.env["account.payment"].with_user(self.user).search([])

    def test_create_alone_does_not_open_editing(self):
        self.role.group_ids = False
        self._screen("purchase.order", perm_create="allow")
        self.user.soles_role_id = self.role
        purchases = self.env["purchase.order"].with_user(self.user)
        purchases.web_save({"partner_id": self.partner.id}, {})
        self._rpc_denied(purchases, "write")

    def test_scope_own_team_all(self):
        """«Solo los suyos» en el rol, y una excepción para quien sí ve todos."""
        self._screen("stock.picking", is_readonly=True)
        screen = self._screen(scope="own", owner_ids=[Command.set(self._owner("user_id").ids)])
        (self.user | self.other).write({"soles_role_id": self.role.id})
        mine, theirs = self._order(self.user), self._order(self.other)
        both = [("id", "in", (mine | theirs).ids)]
        orders = self.env["sale.order"].with_user(self.user)
        self.assertEqual(orders.search(both), mine)
        self.assertEqual(orders.search_count(both), 1)
        with self.assertRaises(AccessError):
            theirs.with_user(self.user).read(["name"])
        lines = [("order_id", "in", (mine | theirs).ids)]
        self.assertEqual(self.env["sale.order.line"].with_user(self.user).search(lines).order_id, mine)
        # el jefe de equipo ve los de su gente
        self.env["crm.team"].create({"name": "Equipo", "user_id": self.user.id, "member_ids": [
            Command.set(self.other.ids)]})
        self.assertEqual(orders.search(both), mine)
        screen.scope = "team"
        self.assertEqual(orders.search(both), mine | theirs)
        self.assertEqual(self.env["sale.order"].with_user(self.other).search(both), mine | theirs)
        screen.scope = "own"
        # la excepción cambia a una sola persona
        exc = self._exception(self.other, target="scope", model_id=self._model("sale.order"), scope="all")
        self.assertEqual(self.env["sale.order"].with_user(self.other).search(both), mine | theirs)
        self.assertEqual(orders.search(both), mine)
        exc.action_end()
        self.assertEqual(self.env["sale.order"].with_user(self.other).search(both), theirs)
        # y al revés: el rol ve todos y una persona solo los suyos, con el dato de su rol
        screen.scope = "all"
        self.assertEqual(orders.search(both), mine | theirs)
        self._exception(target="scope", model_id=self._model("sale.order"), scope="own",
                        owner_ids=[Command.set(self._owner("user_id").ids)])
        self.assertEqual(orders.search(both), mine)

    def test_scope_over_the_odoo_level(self):
        """Con el nivel «solo propios» de Odoo, «Todos» sí abre los demás; la empresa se respeta."""
        self.role.group_ids = self.env.ref("sales_team.group_sale_salesman")
        self.user.soles_role_id = self.role
        mine, theirs = self._order(self.user), self._order(self.other)
        company = self.env["res.company"].create({"name": "Otra empresa"})
        foreign = self.env["sale.order"].create({
            "partner_id": self.partner.id, "user_id": self.user.id, "company_id": company.id})
        domain = [("id", "in", (mine | theirs | foreign).ids)]
        orders = self.env["sale.order"].with_user(self.user)
        self.assertEqual(orders.search(domain), mine)
        self._exception(target="scope", model_id=self._model("sale.order"), scope="all")
        self.assertEqual(orders.search(domain), mine | theirs)
        self._read_form(theirs.with_user(self.user))

    def test_scope_through_the_order(self):
        """El vendedor ve solo las salidas de sus pedidos, aunque el dato esté en el pedido."""
        owner = self._owner("sale_id.user_id", "stock.picking")
        self._screen("stock.picking", is_readonly=True, scope="own", owner_ids=[Command.set(owner.ids)])
        self.user.soles_role_id = self.role
        mine, theirs = self._order(self.user), self._order(self.other)
        (mine | theirs).action_confirm()
        pickings = self.env["stock.picking"].with_user(self.user)
        both = (mine | theirs).picking_ids
        self.assertEqual(pickings.search([("id", "in", both.ids)]), mine.picking_ids)
        self._read_form(mine.picking_ids.with_user(self.user))
        self._read_form(mine.with_user(self.user))
        self._read_form(theirs.with_user(self.user))  # el pedido ajeno abre; su salida no
        with self.assertRaises(AccessError):
            theirs.picking_ids.with_user(self.user).read(["name"])
        moves = self.env["stock.move"].with_user(self.user).search([("picking_id", "in", both.ids)])
        self.assertEqual(moves.picking_id, mine.picking_ids)

    def test_confirm_with_own_scope(self):
        owner = self._owner("sale_id.user_id", "stock.picking")
        self._screen("stock.picking", is_readonly=True, scope="own", owner_ids=[Command.set(owner.ids)])
        self._screen(scope="own", owner_ids=[Command.set(self._owner("user_id").ids)])
        self.user.soles_role_id = self.role
        order = self.env["sale.order"].with_user(self.user).create({"partner_id": self.partner.id, "order_line": [
            Command.create({"product_id": self._order(self.user).order_line.product_id.id})]})
        order.action_confirm()  # los procesos internos siguen funcionando
        self.assertEqual(len(order.picking_ids), 1)

    def test_scope_needs_the_owner(self):
        with self.assertRaises(ValidationError):
            self._screen(scope="own")

    def test_read_denied(self):
        self._screen("crm.team", perm_read="deny")
        self.user.soles_role_id = self.role
        teams = self.env["crm.team"].with_user(self.user)
        self._rpc_denied(teams, "read", "web_search_read", "search_read", "read_group")
        get_public_method(teams, "name_search")  # se puede elegir en otra pantalla
        with self.assertRaises(ValidationError):
            self._screen("res.partner", perm_read="deny", perm_create="allow")

    def test_operations(self):
        self._screen("res.partner", perm_create="deny", perm_unlink="deny")
        self.user.soles_role_id = self.role
        arch = self._view(model="res.partner")[1]
        self.assertEqual((arch.get("create"), arch.get("delete"), arch.get("edit")), ("0", "0", None))
        partners = self.env["res.partner"].with_user(self.user)
        self._rpc_denied(partners, "create", "name_create", "copy", "unlink")
        with self.assertRaises(AccessError):
            partners.web_save({"name": "Nuevo"}, {})
        self.partner.with_user(self.user).web_save({"name": "Cambiado"}, {})
        self.assertEqual(self.partner.name, "Cambiado")

    def test_every_button_of_a_method_and_internal_calls(self):
        self._buttons(self._screen(), "deny", "action_confirm")
        self.user.soles_role_id = self.role
        buttons = self._view()[1].xpath("//button[@name='action_confirm']")
        self.assertGreater(len(buttons), 1)
        self.assertEqual({b.get("invisible") for b in buttons}, {"True"})
        order = self._order(self.user).with_user(self.user)
        order.action_confirm()
        self.assertEqual(order.state, "sale")

    def test_actions_and_reports(self):
        report = self.env.ref("sale.action_report_saleorder")
        action = self.env["ir.actions.server"].create({
            "name": "Prueba", "model_id": self._model("sale.order"), "state": "code", "code": "True",
            "binding_model_id": self._model("sale.order")})
        screen = self._screen()
        self._buttons(screen, "deny", str(report.id), kind="report")
        self._buttons(screen, "deny", str(action.id), kind="action")
        self.user.soles_role_id = self.role
        toolbar = self._view()[0]["toolbar"]
        ids = [a["id"] for key in ("print", "action") for a in toolbar.get(key, [])]
        self.assertNotIn(report.id, ids)
        self.assertNotIn(action.id, ids)
        order = self._order(self.user)
        run = action.with_user(self.user).with_context(active_model="sale.order", active_id=order.id)
        with self.assertRaises(AccessError):
            run.run()
        run.sudo().run()  # así corren las automatizaciones

    def test_quick_permissions(self):
        self.role.write({"quick_print": "deny", "quick_actions": "deny", "quick_duplicate": "deny"})
        self.user.soles_role_id = self.role
        view, arch = self._view()
        self.assertFalse(view["toolbar"].get("print") or view["toolbar"].get("action"))
        self.assertEqual((arch.get("duplicate"), arch.get("soles_no_archive")), ("0", "1"))
        self._rpc_denied(self.env["sale.order"].with_user(self.user), "copy", "action_archive", "toggle_active")
        self._screen(quick_print="allow")  # la pantalla manda sobre el permiso general
        self.assertTrue(self._view()[0]["toolbar"].get("print"))
        self._exception(target="quick", quick="print", mode="deny")  # y la excepción sobre todo
        self.assertFalse(self._view()[0]["toolbar"].get("print"))

    def test_import_and_export(self):
        self.user.soles_role_id = self.role
        partners = self.env["res.partner"].with_user(self.user)
        self.assertEqual(self._view("list", "res.partner")[1].get("import"), "0")
        with self.assertRaises(AccessError):
            partners.load(["name"], [["Importado"]])
        with self.assertRaises(AccessError):
            self.partner.with_user(self.user).export_data(["name"])
        self.role.write({"quick_import": "allow", "quick_export": "allow"})
        self.assertTrue(partners.load(["name"], [["Importado"]])["ids"])
        self.assertTrue(self.user.has_group("base.group_allow_export"))
        self.partner.with_user(self.user).export_data(["name"])
        self._screen(quick_export="deny")
        with self.assertRaises(AccessError):
            self._order(self.user).with_user(self.user).export_data(["name"])
        self.role.quick_export = "deny"
        self.assertFalse(self.user.has_group("base.group_allow_export"))

    def test_consult_only_hides_new_buttons_and_allows_one(self):
        screen = self._screen("stock.picking", is_readonly=True)
        self.user.soles_role_id = self.role
        self.env["ir.ui.view"].create({
            "name": "studio", "model": "stock.picking", "type": "form", "mode": "extension",
            "inherit_id": self.env.ref("stock.view_picking_form").id,
            "arch": '<header position="inside"><button name="action_nuevo_boton" type="action"'
                    ' string="Nuevo"/></header>'.replace("action_nuevo_boton", str(
                        self.env.ref("sale.action_orders").id))})
        self.assertFalse(self._shown(str(self.env.ref("sale.action_orders").id), "stock.picking"))
        self.assertFalse(self._shown("button_validate", "stock.picking"))
        self._buttons(screen, "allow", "button_validate")
        self.assertTrue(self._shown("button_validate", "stock.picking"))
        get_public_method(self.env["stock.picking"].with_user(self.user), "button_validate")

    def test_catalog_reads_odoo(self):
        self.env["ir.ui.view"].create({
            "name": "studio", "model": "sale.order", "type": "form", "mode": "extension",
            "inherit_id": self.env.ref("sale.view_order_form").id,
            "arch": '<header position="inside"><button name="action_lock" type="object"'
                    ' string="Botón de Studio"/></header>'})
        self.env["soles.access.element"]._refresh_catalog()
        self.assertIn("Botón de Studio", self._element("action_lock").name)
        self.assertEqual(self._element("action_lock").object_method, "sale.order.action_lock")
        report = self.env.ref("sale.action_report_saleorder")
        self.assertEqual(self._element(str(report.id), kind="report").object_method, "sale.action_report_saleorder")
        # También los asistentes y las pantallas que nadie ha configurado.
        self.assertTrue(self.env["soles.access.element"].search(
            [("object_method", "=", "sale.advance.payment.inv.create_invoices")]))

    def test_screen_form(self):
        with Form(self.role) as role, role.screen_ids.new() as screen:
            screen.model_id = self.env["ir.model"]._get("sale.order")
            screen.blocked_ids.add(self._element("action_confirm"))
            screen.is_readonly = True
            self.assertEqual((screen.perm_read, screen.perm_write), ("allow", "deny"))
            screen.is_readonly = False
            self.assertFalse(screen.perm_write)
        self.assertEqual(self.role.blocked_element_ids, self._element("action_confirm"))

    def test_add_a_method_from_the_list(self):
        """«Nuevo» en la lista de botones: objeto y método, por un administrador de accesos."""
        manager = new_test_user(
            self.env, "soles_jefe4", groups="base.group_user,soles_access.group_access_manager")
        elements = self.env["soles.access.element"].with_user(manager)
        with Form(elements, "soles_access.view_access_element_form") as form:
            form.model_id = self.env["ir.model"]._get("sale.order")
            form.technical = "message_post"
        self.assertEqual((form.record.kind, form.record.is_manual), ("button", True))
        found = elements.name_create("sale.order.action_confirm")
        self.assertEqual(found[0], self._element("action_confirm").id)
        with self.assertRaises(UserError):
            elements.create({"model_id": self._model("sale.order"), "technical": "no_existe"})
        with self.assertRaises(AccessError):
            form.record.with_user(manager).write({"technical": "otro"})

    def test_block_by_object_and_method(self):
        """Se bloquea un método aunque no tenga botón, y sigue bloqueado al releer las vistas."""
        Element = self.env["soles.access.element"]
        element = Element._from_method("sale.order", "action_quotation_sent()")
        self.assertEqual(element.technical, "action_quotation_sent")
        self.assertEqual(Element._from_method("sale.order", "action_confirm"), self._element("action_confirm"))
        for bad in (("sale.order", "no_existe"), ("sale.order", "_action_confirm"), ("no.existe", "write")):
            with self.assertRaises(UserError):
                Element._from_method(*bad)
        method = Element._from_method("sale.order", "message_post")
        self.assertTrue(method.is_manual)
        self._screen(line_ids=[Command.create({"element_id": e.id, "mode": "deny"}) for e in element | method])
        self.user.soles_role_id = self.role
        Element._refresh_catalog()
        self.assertTrue(method.active)
        order = self.env["sale.order"].with_user(self.user)
        self._rpc_denied(order, "action_quotation_sent", "message_post")
        # también en un asistente
        wizard = Element._from_method("sale.advance.payment.inv", "create_invoices")
        self._screen("sale.advance.payment.inv", line_ids=[
            Command.create({"element_id": wizard.id, "mode": "deny"})])
        self._rpc_denied(self.env["sale.advance.payment.inv"].with_user(self.user), "create_invoices")

    def test_read_access_follows_the_role(self):
        self.role.group_ids = False
        self.user.soles_role_id = self.role
        purchases = self.env["purchase.order"].with_user(self.user)
        self.assertFalse(purchases.has_access("read"))
        screen = self._screen("purchase.order", is_readonly=True)
        self.assertTrue(purchases.has_access("read"))
        self.assertFalse(purchases.has_access("write"))
        screen.unlink()
        self.assertFalse(purchases.has_access("read"))
        self.assertFalse(self.role.group_id)

    def test_hidden_relations_do_not_leak(self):
        self.role.group_ids = False
        self._screen("res.partner", is_readonly=True)
        self.user.soles_role_id = self.role
        shown = self.env["soles.access.profile"]._visible_relations("res.partner")[0]
        for model in [m for m, visible in shown.items() if not visible]:
            records = self.env[model].with_user(self.user)
            if records.has_access("read") and not self.user._soles_reads_elsewhere(model):
                self.assertFalse(records.search_count([]), model)

    def test_configure_from_the_screen(self):
        manager = new_test_user(
            self.env, "soles_jefe2", groups="base.group_user,soles_access.group_access_manager")
        action = self.env["soles.access.screen"].with_user(manager).action_open_config("sale.order")
        role = self.env["soles.access.role"].create({"name": "Plano"})
        with Form(self.env[action["res_model"]].with_user(manager).with_context(**action["context"])) as form:
            form.role_id = role
            self.assertFalse(form.blocked_ids)
            form.blocked_ids.add(self._element("action_confirm"))
        form.record.action_apply()
        self.assertEqual(role.blocked_element_ids, self._element("action_confirm"))
        again = form.record.create({"role_id": role.id, "model_id": self._model("sale.order")})
        self.assertEqual(again.blocked_ids, self._element("action_confirm"))
        again.blocked_ids = False
        again.action_apply()
        self.assertFalse(role.screen_ids)
        with self.assertRaises(AccessError):
            self.env["soles.access.screen"].with_user(self.user).action_open_config("sale.order")


@tagged("post_install", "-at_install")
class TestScreensHttp(SolesCommon, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._prepare()

    def test_print_and_pivot_routes(self):
        report = self.env.ref("sale.action_report_saleorder")
        url = f"/report/html/{report.report_name}/{self._order(self.user).id}"
        self.authenticate("soles_uno", "soles_uno")
        data = {"csrf_token": http.Request.csrf_token(self), "data": (
            '{"title": "x", "model": "sale.report", "col_group_headers": [], "measure_headers": [], '
            '"origin_headers": [], "rows": [], "measure_count": 0, "origin_count": 0}')}
        self.assertEqual(self.url_open(url).status_code, 200)
        self.assertEqual(self.url_open("/web/pivot/export_xlsx", data=data).status_code, 200)
        self.role.quick_print = "deny"
        self.user.soles_role_id = self.role
        for blocked in (self.url_open(url), self.url_open("/web/pivot/export_xlsx", data=data)):
            self.assertEqual(blocked.status_code, 403)
            self.assertIn("Tu rol no permite", blocked.text)
