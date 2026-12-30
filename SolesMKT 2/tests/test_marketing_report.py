"""Pruebas de integración para ejecutar en Odoo con una base de pruebas preparada.

Requieren el campo Studio de origen y configuración contable para publicar
facturas. Complementan las pruebas SQL locales; no se ejecutan con Python solo.
"""

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestMarketingReport(TransactionCase):

    @classmethod
    def setUpClass(cls):

        super().setUpClass()

        cls.Partner = cls.env['res.partner']

        cls.Lead = cls.env['crm.lead']

        cls.Report = cls.env['soles.marketing.report']

        cls.SaleOrder = cls.env['sale.order']

        cls.Product = cls.env['product.product']

        cls.currency_usd = cls.env.ref('base.USD')

        cls.company = cls.env.company

        # =============================================
        # CONTACTO DE MARKETING
        # =============================================

        cls.marketing_partner = cls.Partner.create({

            'name': 'Cliente MKT - Prueba',

            'x_studio_origen_de_cliente': 'MKT',

            'user_id': cls.env.user.id,

            'company_id': cls.company.id,

        })

        # =============================================
        # CONTACTO SIN ORIGEN DE MARKETING
        # =============================================

        cls.normal_partner = cls.Partner.create({

            'name': 'Cliente normal - Prueba',

            'x_studio_origen_de_cliente': False,

            'company_id': cls.company.id,

        })

        # =============================================
        # PRODUCTO DE PRUEBA
        # =============================================

        cls.product = cls.Product.create({

            'name': 'Producto MKT - Prueba',

            'type': 'service',

            'list_price': 1000.00,

            'invoice_policy': 'order',

            'taxes_id': [(5, 0, 0)],

        })

        # =============================================
        # LISTA DE PRECIOS EN USD
        # =============================================

        cls.pricelist = cls.env['product.pricelist'].create({

            'name': 'Lista USD - Prueba MKT',

            'currency_id': cls.currency_usd.id,

            'company_id': cls.company.id,

        })

    # =================================================
    # MÉTODOS AUXILIARES
    # =================================================

    def _get_report_line(self, partner):

        self.env.flush_all()

        self.Report.invalidate_model()

        return self.Report.search([

            ('partner_id', '=', partner.id),

        ])

    def _create_sale_order(self, partner, amount=1000.00):

        return self.SaleOrder.create({

            'partner_id': partner.id,

            'company_id': self.company.id,

            'pricelist_id': self.pricelist.id,

            'order_line': [

                (0, 0, {

                    'product_id': self.product.id,

                    'name': self.product.name,

                    'product_uom_qty': 1,

                    'price_unit': amount,

                    'tax_id': [(5, 0, 0)],

                }),

            ],

        })

    # =================================================
    # PRUEBA 01
    # CONTACTO DE MARKETING
    # =================================================

    def test_marketing_contact_visible(self):

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertEqual(len(report), 1)

        self.assertEqual(
            report.partner_id,
            self.marketing_partner
        )

        self.assertEqual(
            report.customer_origin,
            'MKT'
        )

    # =================================================
    # PRUEBA 02
    # EXCLUSIÓN DE CONTACTOS
    # =================================================

    def test_normal_contact_not_visible(self):

        report = self._get_report_line(
            self.normal_partner
        )

        self.assertFalse(report)

    # =================================================
    # PRUEBA 03
    # IMPORTES INICIALES
    # =================================================

    def test_initial_amounts(self):

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertEqual(report.quotation_count, 0)

        self.assertEqual(report.quotation_amount, 0)

        self.assertEqual(report.sale_count, 0)

        self.assertEqual(report.sale_amount, 0)

        self.assertEqual(report.invoiced_amount, 0)

        self.assertEqual(report.credit_note_amount, 0)

        self.assertEqual(report.net_invoiced_amount, 0)

    # =================================================
    # PRUEBA 04
    # VENDEDOR ASIGNADO
    # =================================================

    def test_assigned_salesperson(self):

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertEqual(
            report.user_id,
            self.marketing_partner.user_id
        )

    # =================================================
    # PRUEBA 05
    # MONEDA USD
    # =================================================

    def test_report_currency(self):

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertEqual(
            report.currency_id,
            self.currency_usd
        )

    # =================================================
    # PRUEBA 06
    # TRANSFERENCIA DEL ORIGEN
    # =================================================

    def test_crm_origin_transfer(self):

        lead = self.Lead.create({

            'name': 'Lead MKT - Prueba',

            'contact_name': 'Contacto MKT - Prueba',

            'type': 'lead',

            'x_studio_origen_de_cliente': 'MKT',

        })

        values = lead._create_customer()

        self.assertEqual(

            values.x_studio_origen_de_cliente,

            'MKT',

        )

    # =================================================
    # PRUEBA 07
    # EXCLUSIÓN DE BORRADORES
    # =================================================

    def test_draft_quotation_excluded(self):

        self._create_sale_order(
            self.marketing_partner,
            1500.00
        )

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertEqual(report.quotation_count, 0)

        self.assertEqual(report.quotation_amount, 0)

        self.assertEqual(report.sale_count, 0)

    # =================================================
    # PRUEBA 08
    # COTIZACIÓN ENVIADA
    # =================================================

    def test_sent_quotation(self):

        order = self._create_sale_order(
            self.marketing_partner,
            1500.00
        )

        order.action_quotation_sent()

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertEqual(
            report.quotation_count,
            1
        )

        self.assertAlmostEqual(
            report.quotation_amount,
            order.amount_total,
            places=2
        )

    # =================================================
    # PRUEBA 09
    # ORDEN CONFIRMADA
    # =================================================

    def test_confirmed_sale_order(self):

        order = self._create_sale_order(
            self.marketing_partner,
            2000.00
        )

        order.action_confirm()

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertEqual(report.sale_count, 1)
        self.assertEqual(report.sale_ids.order_id, order)

        self.assertAlmostEqual(

            report.sale_amount,

            order.amount_total,

            places=2,

        )

        self.assertEqual(
            report.quotation_count,
            0
        )

    # =================================================
    # PRUEBA 10
    # ORDEN CANCELADA
    # =================================================

    def test_cancelled_sale_order(self):

        order = self._create_sale_order(
            self.marketing_partner,
            3000.00
        )

        order.with_context(
            disable_cancel_warning=True
        ).action_cancel()

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertEqual(report.quotation_count, 0)

        self.assertEqual(report.sale_count, 0)

        self.assertEqual(report.sale_amount, 0)

    # =================================================
    # PRUEBA 11
    # MÚLTIPLES ÓRDENES DE VENTA
    # =================================================

    def test_multiple_sale_orders(self):

        first_order = self._create_sale_order(
            self.marketing_partner,
            1000.00
        )

        second_order = self._create_sale_order(
            self.marketing_partner,
            2500.00
        )

        first_order.action_confirm()

        second_order.action_confirm()

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertEqual(
            report.sale_count,
            2
        )

        self.assertAlmostEqual(

            report.sale_amount,

            first_order.amount_total
            + second_order.amount_total,

            places=2,

        )

    # =================================================
    # PRUEBA 12
    # FACTURACIÓN ORIGINAL
    # =================================================

    def test_posted_invoice(self):

        order = self._create_sale_order(
            self.marketing_partner,
            5000.00
        )

        order.action_confirm()

        invoice = order._create_invoices()

        invoice.action_post()

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertAlmostEqual(

            report.invoiced_amount,

            invoice.amount_total,

            places=2,

        )

        self.assertAlmostEqual(

            report.net_invoiced_amount,

            invoice.amount_total,

            places=2,

        )

    # =================================================
    # PRUEBA 13
    # NOTA DE CRÉDITO TOTAL
    # =================================================

    def test_credit_note(self):

        order = self._create_sale_order(
            self.marketing_partner,
            5000.00
        )

        order.action_confirm()

        invoice = order._create_invoices()

        invoice.action_post()

        credit_note = invoice._reverse_moves(

            default_values_list=[{

                'ref': 'Nota de crédito - Prueba MKT',

            }],

            cancel=False,

        )

        credit_note.action_post()
        self.env.flush_all()

        report = self._get_report_line(
            self.marketing_partner
        )

        self.assertAlmostEqual(

            report.invoiced_amount,

            invoice.amount_total,

            places=2,

        )

        self.assertAlmostEqual(

            report.credit_note_amount,

            credit_note.amount_total,

            places=2,

        )

        self.assertAlmostEqual(

            report.net_invoiced_amount,

            invoice.amount_total
            - credit_note.amount_total,

            places=2,

        )

    def test_invoice_drilldown(self):
        order = self._create_sale_order(self.marketing_partner)
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        report = self._get_report_line(self.marketing_partner)
        self.assertEqual(report.invoice_count, 1)
        self.assertEqual(report.invoice_ids.move_id, invoice)
        self.assertEqual(report.invoiced_amount, sum(report.invoice_ids.mapped('amount')))
