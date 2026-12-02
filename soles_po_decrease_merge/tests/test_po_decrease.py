# -*- coding: utf-8 -*-
from odoo import Command, fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestPoDecrease(TransactionCase):
    """Escenarios reproducidos en staging de Soles (P07288-P07291)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.foreign = cls.env['res.currency'].with_context(active_test=False).search(
            [('id', '!=', cls.company.currency_id.id), ('name', 'in', ('USD', 'EUR'))], limit=1)
        cls.foreign.active = True
        cls.env['res.currency.rate'].search([('currency_id', '=', cls.foreign.id)]).unlink()
        cls.rate = cls.env['res.currency.rate'].create({
            'currency_id': cls.foreign.id, 'company_id': cls.company.id,
            'name': fields.Date.today(), 'rate': 1 / 18.67})
        cls.vendor = cls.env['res.partner'].create({'name': 'Proveedor prueba'})
        cls.product = cls.env['product.product'].create(
            {'name': 'Módulo prueba', 'type': 'consu', 'is_storable': True})

    def _po(self, price=90.0):
        po = self.env['purchase.order'].create({
            'partner_id': self.vendor.id, 'currency_id': self.foreign.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 720, 'price_unit': price})]})
        po.button_confirm()
        if po.state == 'done':
            po.button_unlock()
        return po

    def _check_no_return(self, po, qty=594):
        self.env.flush_all()
        returns = po.picking_ids.filtered(
            lambda p: p.state != 'cancel' and p.location_dest_id.usage == 'supplier')
        self.assertFalse(returns, 'No debe crearse una salida al proveedor')
        receipt = po.picking_ids.filtered(lambda p: p.state not in ('cancel', 'done'))
        self.assertEqual(len(receipt), 1)
        self.assertEqual(sum(receipt.move_ids.filtered(lambda m: m.state != 'cancel').mapped('product_uom_qty')), qty)

    def test_01_sin_cambio_tc(self):
        po = self._po()
        po.order_line.product_qty = 594
        self._check_no_return(po)

    def test_02_cambio_tc(self):
        po = self._po()
        self.rate.rate = 1 / 19.50
        self.env.flush_all()
        po.order_line.product_qty = 594
        self._check_no_return(po)

    def test_03_precio_lista_distinto(self):
        self.env['product.supplierinfo'].create({
            'partner_id': self.vendor.id, 'product_tmpl_id': self.product.product_tmpl_id.id,
            'price': 70.0, 'currency_id': self.foreign.id, 'min_qty': 1})
        po = self._po(price=90.0)
        po.order_line.product_qty = 594
        self._check_no_return(po)

    def test_04_subir_cantidad(self):
        po = self._po()
        self.rate.rate = 1 / 19.50
        self.env.flush_all()
        po.order_line.product_qty = 800
        self._check_no_return(po, qty=800)
