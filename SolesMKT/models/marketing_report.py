"""Resumen por cliente MKT y documentos de detalle obtenidos por consulta SQL.

Ambos modelos comparten las reglas de selección y reparto de importes para que
los totales del listado coincidan con el desglose de cada cliente.
"""

from odoo import fields, models
from odoo.tools import SQL


class SolesMarketingReport(models.Model):
    """Una fila por contacto activo de Marketing en la compañía actual."""

    _name = 'soles.marketing.report'

    _description = 'Datos de Marketing'

    # Los registros proceden de _table_query; no se crea una tabla de resultados.
    _auto = False

    _rec_name = 'partner_id'

    _order = 'partner_id asc'

    # Indica qué datos de origen deben sincronizarse con la base antes de leer
    # el SQL, incluso si se modificaron dentro de la misma operación de Odoo.
    _depends = {
        'res.partner': ['active', 'company_id', 'user_id', 'x_studio_origen_de_cliente'],
        'sale.order': ['partner_id', 'state', 'invoice_status', 'amount_total',
                       'company_id', 'currency_id', 'name', 'date_order', 'client_order_ref'],
        'sale.order.line': ['order_id', 'display_type', 'is_downpayment',
                            'product_uom_qty', 'product_uom', 'invoice_lines'],
        'account.move': ['company_id', 'currency_id', 'state', 'move_type',
                         'reversed_entry_id', 'amount_total', 'name', 'invoice_date',
                         'invoice_origin'],
        'account.move.line': ['move_id', 'price_total', 'display_type', 'quantity',
                              'product_uom_id'],
    }

    # =====================================================
    # INFORMACIÓN DEL CONTACTO
    # =====================================================

    partner_id = fields.Many2one(
        comodel_name='res.partner',
        string='Cliente',
        readonly=True,
    )

    customer_origin = fields.Char(
        string='Origen del cliente',
        readonly=True,
    )

    user_id = fields.Many2one(
        comodel_name='res.users',
        string='Vendedor',
        readonly=True,
    )

    company_id = fields.Many2one(
        comodel_name='res.company',
        string='Compañía',
        readonly=True,
    )

    currency_id = fields.Many2one(
        comodel_name='res.currency',
        string='Moneda',
        readonly=True,
    )

    # =====================================================
    # COTIZACIONES
    # =====================================================

    quotation_count = fields.Integer(
        string='Cotizaciones',
        readonly=True,
    )

    quotation_amount = fields.Monetary(
        string='Total cotizado',
        currency_field='currency_id',
        readonly=True,
    )

    # =====================================================
    # ÓRDENES DE VENTA
    # =====================================================

    sale_count = fields.Integer(
        string='Órdenes de venta',
        readonly=True,
    )

    sale_amount = fields.Monetary(
        string='Total vendido',
        currency_field='currency_id',
        readonly=True,
    )

    # =====================================================
    # FACTURACIÓN
    # =====================================================

    invoiced_amount = fields.Monetary(
        string='Facturación original',
        currency_field='currency_id',
        readonly=True,
    )

    credit_note_amount = fields.Monetary(
        string='Notas de crédito',
        currency_field='currency_id',
        readonly=True,
    )

    net_invoiced_amount = fields.Monetary(
        string='Facturación neta',
        currency_field='currency_id',
        readonly=True,
    )

    # =====================================================
    # CONTADORES Y DESGLOSES
    # =====================================================

    invoice_count = fields.Integer('Facturas', readonly=True)
    credit_note_count = fields.Integer('Notas de crédito', readonly=True)
    # Cada pestaña filtra el mismo modelo de detalle por tipo de documento.
    # report_id coincide con el ID del contacto, usado también como ID del resumen.
    quotation_ids = fields.One2many(
        'soles.marketing.document', 'report_id',
        domain=[('kind', '=', 'sent')], readonly=True,
    )
    sale_ids = fields.One2many(
        'soles.marketing.document', 'report_id',
        domain=[('kind', '=', 'sale')], readonly=True,
    )
    invoice_ids = fields.One2many(
        'soles.marketing.document', 'report_id',
        domain=[('kind', '=', 'out_invoice')], readonly=True,
    )
    credit_note_ids = fields.One2many(
        'soles.marketing.document', 'report_id',
        domain=[('kind', '=', 'out_refund')], readonly=True,
    )

    def action_open_tab(self):
        """Abre los documentos del cliente según el botón seleccionado.

        La vista envía mkt_tab en el contexto: quotation, sale, invoice o
        credit_note. La acción devuelve un listado filtrado, no crea documentos.
        """
        self.ensure_one()
        self.check_access('read')
        key = self.env.context.get('mkt_tab')
        title, kind = {
            'quotation': ('Cotizaciones', 'sent'), 'sale': ('Órdenes de venta', 'sale'),
            'invoice': ('Facturas', 'out_invoice'), 'credit_note': ('Notas de crédito', 'out_refund'),
        }[key]
        return {
            'name': title, 'type': 'ir.actions.act_window',
            'res_model': 'soles.marketing.document', 'view_mode': 'list',
            'domain': [('report_id', '=', self.id), ('kind', '=', kind)],
        }

    def _document_ctes(self):
        """Prepara los bloques SQL que comparten el resumen y el detalle.

        Una CTE es una consulta con nombre dentro de WITH. Aquí se seleccionan
        contactos y documentos, se reparte cada factura entre sus órdenes y se
        obtiene un importe por documento y contacto. Solo se consulta USD.
        """

        company_id = self.env.company.id

        currency_id = self.env.ref('base.USD').id

        partners = self.env['res.partner']
        contacts = partners._search(partners._get_soles_mkt_domain())
        # Las subconsultas ORM delimitan los registros visibles al usuario.
        # Sin acceso al modelo de ventas o facturas se usa un conjunto vacío.
        sale_orders = self.env['sale.order']
        orders = (sale_orders._search([('company_id', '=', company_id)]).select()
                  if sale_orders.has_access('read') else SQL('SELECT NULL::integer WHERE FALSE'))
        moves = self.env['account.move']
        visible_moves = (moves._search([('company_id', '=', company_id)]).select()
                         if moves.has_access('read') else SQL('SELECT NULL::integer WHERE FALSE'))

        return SQL(
            """
            WITH


            -- Compañía actual, USD y valor técnico de origen; no hay conversión.
            report_parameters AS (

                SELECT
                    %s::integer AS company_id,
                    %s::integer AS currency_id,
                    'MKT'::varchar AS marketing_origin

            ),


            -- Mantiene contactos visibles, activos y de la compañía o compartidos.
            marketing_contacts AS (

                SELECT

                    partner.id AS partner_id,

                    partner.x_studio_origen_de_cliente
                        AS origin,

                    partner.user_id AS user_id,

                    params.company_id AS company_id,

                    params.currency_id AS currency_id

                FROM res_partner AS partner

                CROSS JOIN report_parameters AS params

                WHERE
                    partner.active IS TRUE AND partner.id IN (%s)

                    AND partner.x_studio_origen_de_cliente
                        = params.marketing_origin

                    AND (
                        partner.company_id IS NULL

                        OR partner.company_id
                            = params.company_id
                    )

            ),


            -- Estado actual: cotizaciones enviadas y órdenes confirmadas en USD.
            commercial_orders AS (

                SELECT

                    so.id AS order_id,

                    so.partner_id AS partner_id,

                    so.state AS state,

                    so.invoice_status AS invoice_status,

                    so.amount_total AS amount_total

                FROM sale_order AS so

                CROSS JOIN report_parameters AS params

                WHERE

                    so.company_id = params.company_id AND so.id IN (%s)

                    AND so.currency_id = params.currency_id

                    AND so.state IN ('sent', 'sale')

                    -- Filtrar aquí evita resumir ventas ajenas a Marketing.
                    AND so.partner_id IN (SELECT partner_id FROM marketing_contacts)

            ),


            -- Una cotización confirmada deja este grupo y pasa a sale_summary.
            quotation_summary AS (

                SELECT

                    orders.partner_id,

                    COUNT(*) AS quotation_count,

                    SUM(
                        orders.amount_total
                    ) AS quotation_amount

                FROM commercial_orders AS orders

                WHERE orders.state = 'sent'

                GROUP BY orders.partner_id

            ),


            sale_summary AS (

                SELECT

                    orders.partner_id,

                    COUNT(*) AS sale_count,

                    SUM(
                        orders.amount_total
                    ) AS sale_amount

                FROM commercial_orders AS orders

                WHERE orders.state = 'sale'

                GROUP BY orders.partner_id

            ),


            -- Solo facturas y NC de cliente publicadas, independientemente del pago.
            posted_moves AS (

                SELECT

                    move.id AS move_id,

                    move.move_type AS move_type,

                    move.reversed_entry_id
                        AS reversed_entry_id,

                    move.amount_total AS amount_total

                FROM account_move AS move

                CROSS JOIN report_parameters AS params

                WHERE

                    move.company_id = params.company_id AND move.id IN (%s)

                    AND move.currency_id = params.currency_id

                    AND move.state = 'posted'

                    AND move.move_type IN (
                        'out_invoice',
                        'out_refund'
                    )

            ),


            -- Obtener una sola vez las líneas de las órdenes MKT visibles.
            marketing_sale_lines AS (
                SELECT line.id, line.order_id, line.display_type,
                       line.is_downpayment, line.product_uom_qty, line.product_uom
                FROM sale_order_line line
                JOIN commercial_orders orders ON orders.order_id = line.order_id
                WHERE orders.state = 'sale'
            ),

            linked_move_ids AS (
                SELECT DISTINCT ml.move_id
                FROM marketing_sale_lines line
                JOIN sale_order_line_invoice_rel relation ON relation.order_line_id = line.id
                JOIN account_move_line ml ON ml.id = relation.invoice_line_id
            ),

            -- Conservar documentos enlazados y NC que revierten esas facturas.
            -- posted_moves se mantiene para consultar el nombre del origen visible.
            relevant_posted_moves AS (
                SELECT * FROM posted_moves
                WHERE move_id IN (SELECT move_id FROM linked_move_ids)
                   OR reversed_entry_id IN (SELECT move_id FROM linked_move_ids)
            ),

            -- Sumar por línea y unidad una vez, sin repetir SUM por cada orden.
            original_line_quantities AS (
                SELECT relation.order_line_id, ml.product_uom_id,
                       SUM(ml.quantity) AS quantity
                FROM marketing_sale_lines line
                JOIN sale_order_line_invoice_rel relation ON relation.order_line_id = line.id
                JOIN account_move_line ml ON ml.id = relation.invoice_line_id
                JOIN relevant_posted_moves move ON move.move_id = ml.move_id
                WHERE move.move_type = 'out_invoice'
                GROUP BY relation.order_line_id, ml.product_uom_id
            ),

            order_invoice_coverage AS (
                SELECT line.order_id, COUNT(*) AS product_lines,
                       COUNT(*) FILTER (
                           WHERE line.product_uom_qty > COALESCE(original.quantity, 0)
                       ) AS uncovered_lines
                FROM marketing_sale_lines line
                LEFT JOIN original_line_quantities original
                    ON original.order_line_id = line.id
                   AND original.product_uom_id = line.product_uom
                WHERE line.display_type IS NULL AND NOT line.is_downpayment
                  AND line.product_uom_qty > 0
                GROUP BY line.order_id
            ),

            -- Conserva la regla de facturación original tras una devolución.
            invoiced_orders AS (
                SELECT orders.order_id, orders.partner_id
                FROM commercial_orders orders
                LEFT JOIN order_invoice_coverage coverage ON coverage.order_id = orders.order_id
                WHERE orders.state = 'sale'
                  AND (orders.invoice_status = 'invoiced'
                       OR (coverage.product_lines > 0 AND coverage.uncovered_lines = 0))
            ),


            -- Relación real entre líneas de factura y venta; DISTINCT evita repetir
            -- una misma línea por varias líneas de venta de la misma orden.
            invoice_order_links AS (

                SELECT DISTINCT

                    move.move_id,

                    aml.id AS invoice_line_id,

                    sol.order_id AS order_id,

                    ABS(
                        COALESCE(aml.price_total, 0)
                    ) AS line_amount

                FROM relevant_posted_moves AS move

                INNER JOIN account_move_line AS aml

                    ON aml.move_id = move.move_id

                INNER JOIN sale_order_line_invoice_rel
                    AS relation

                    ON relation.invoice_line_id = aml.id

                INNER JOIN sale_order_line AS sol

                    ON sol.id = relation.order_line_id

                -- Incluir todas las órdenes de cada documento seleccionado, incluso
                -- las ajenas a MKT, para conservar su proporción y no inflar totales.
                WHERE aml.display_type = 'product'

            ),


            -- Si una línea pertenece a varias órdenes, divide su peso entre ellas.
            invoice_line_weights AS (

                SELECT

                    links.move_id,

                    links.order_id,

                    links.line_amount
                    /
                    NULLIF(
                        COUNT(*) OVER (
                            PARTITION BY
                                links.move_id,
                                links.invoice_line_id
                        ),
                        0
                    ) AS allocated_amount

                FROM invoice_order_links AS links

            ),


            -- Acumula los pesos de las líneas para cada documento y orden.
            invoice_order_weights AS (

                SELECT

                    weights.move_id,

                    weights.order_id,

                    SUM(
                        weights.allocated_amount
                    ) AS order_weight

                FROM invoice_line_weights AS weights

                GROUP BY

                    weights.move_id,

                    weights.order_id

            ),


            -- Convierte los pesos en proporciones; si suman cero, reparte por igual.
            direct_allocations AS (

                SELECT

                    weights.move_id,

                    weights.order_id,

                    CASE

                        WHEN SUM(
                            weights.order_weight
                        ) OVER (
                            PARTITION BY weights.move_id
                        ) > 0

                        THEN

                            weights.order_weight

                            /

                            SUM(
                                weights.order_weight
                            ) OVER (
                                PARTITION BY weights.move_id
                            )

                        ELSE

                            1.0

                            /

                            COUNT(*) OVER (
                                PARTITION BY weights.move_id
                            )

                    END AS allocation_ratio

                FROM invoice_order_weights AS weights

            ),


            -- Una NC sin enlaces propios hereda el reparto de la factura revertida.
            -- Si tiene enlaces directos, no se añade esta vía para evitar duplicarla.
            reversed_allocations AS (

                SELECT

                    refund.move_id AS move_id,

                    original.order_id AS order_id,

                    original.allocation_ratio
                        AS allocation_ratio

                FROM relevant_posted_moves AS refund

                INNER JOIN direct_allocations AS original

                    ON original.move_id
                        = refund.reversed_entry_id

                WHERE

                    refund.move_type = 'out_refund'

                    AND NOT EXISTS (

                        SELECT 1

                        FROM direct_allocations AS direct

                        WHERE direct.move_id = refund.move_id

                    )

            ),


            all_allocations AS (

                SELECT

                    move_id,

                    order_id,

                    allocation_ratio

                FROM direct_allocations

                UNION ALL

                SELECT

                    move_id,

                    order_id,

                    allocation_ratio

                FROM reversed_allocations

            ),



            -- Aplica el reparto al total con impuestos y filtra órdenes facturadas.
            -- Agrupa antes de contar: varias órdenes del cliente no duplican factura.
            -- El redondeo se hace por documento y contacto, a dos decimales.
            amounts AS (
                SELECT o.partner_id, m.move_id, m.move_type, m.reversed_entry_id,
                       ROUND(SUM(m.amount_total * a.allocation_ratio), 2) AS amount
                FROM all_allocations a
                JOIN posted_moves m ON m.move_id = a.move_id
                JOIN invoiced_orders o ON o.order_id = a.order_id
                GROUP BY o.partner_id, m.move_id, m.move_type, m.reversed_entry_id
            )
            """, company_id, currency_id, contacts.select(), orders, visible_moves,
        )

    @property
    def _table_query(self):
        """Une los totales a los contactos, incluidos aquellos sin documentos.

        LEFT JOIN conserva esos contactos y COALESCE sustituye importes ausentes
        por cero. El ID del contacto identifica de forma estable la fila.
        """
        return SQL("""
            %s,
            invoice_summary AS (
                SELECT partner_id,
                       COUNT(*) FILTER (WHERE move_type='out_invoice') AS invoice_count,
                       COUNT(*) FILTER (WHERE move_type='out_refund') AS credit_note_count,
                       SUM(amount) FILTER (WHERE move_type='out_invoice') AS invoiced_amount,
                       SUM(amount) FILTER (WHERE move_type='out_refund') AS credit_note_amount
                FROM amounts GROUP BY partner_id
            )
            SELECT
                contact.partner_id AS id,
                COALESCE(invoice.invoice_count, 0) AS invoice_count,
                COALESCE(invoice.credit_note_count, 0) AS credit_note_count,

                contact.partner_id AS partner_id,

                contact.origin AS customer_origin,

                contact.user_id AS user_id,

                contact.company_id AS company_id,

                contact.currency_id AS currency_id,

                COALESCE(
                    quotation.quotation_count,
                    0
                )::integer AS quotation_count,

                COALESCE(
                    quotation.quotation_amount,
                    0
                ) AS quotation_amount,

                COALESCE(
                    sale.sale_count,
                    0
                )::integer AS sale_count,

                COALESCE(
                    sale.sale_amount,
                    0
                ) AS sale_amount,

                COALESCE(
                    invoice.invoiced_amount,
                    0
                ) AS invoiced_amount,

                COALESCE(
                    invoice.credit_note_amount,
                    0
                ) AS credit_note_amount,

                (
                    COALESCE(
                        invoice.invoiced_amount,
                        0
                    )

                    -

                    COALESCE(
                        invoice.credit_note_amount,
                        0
                    )

                ) AS net_invoiced_amount

            FROM marketing_contacts AS contact

            LEFT JOIN quotation_summary AS quotation

                ON quotation.partner_id = contact.partner_id

            LEFT JOIN sale_summary AS sale

                ON sale.partner_id = contact.partner_id

            LEFT JOIN invoice_summary AS invoice

                ON invoice.partner_id = contact.partner_id

        """, self._document_ctes())


class SolesMarketingDocument(models.Model):
    """Una fila por orden, o por factura/NC y contacto, para las cuatro pestañas."""
    _name = 'soles.marketing.document'
    _description = 'Documentos de Marketing'
    _auto = False
    _rec_name = 'reference'
    _order = 'date desc, id desc'
    _depends = SolesMarketingReport._depends

    report_id = fields.Many2one('soles.marketing.report', readonly=True)
    kind = fields.Char(readonly=True)
    reference = fields.Char('Documento', readonly=True)
    date = fields.Date('Fecha', readonly=True)
    source = fields.Char('Origen', readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)
    amount = fields.Monetary('Total USD', readonly=True)
    credit = fields.Monetary('NC vinculadas', readonly=True)
    net = fields.Monetary('Neto USD', readonly=True)
    order_id = fields.Many2one('sale.order', readonly=True)
    move_id = fields.Many2one('account.move', readonly=True)
    # Estos campos se leen del documento original; no se copian a otra tabla.
    user_id = fields.Many2one(related='order_id.user_id', string='Vendedor', readonly=True)
    order_state = fields.Selection(related='order_id.state', string='Estado', readonly=True)
    invoice_status = fields.Selection(
        related='order_id.invoice_status', string='Estado de facturación', readonly=True,
    )
    payment_state = fields.Selection(
        related='move_id.payment_state', string='Estado de pago', readonly=True,
    )
    reason = fields.Char(related='move_id.ref', string='Referencia / motivo', readonly=True)

    def action_open_document(self):
        """Abre la orden o el movimiento original tras comprobar acceso de lectura."""
        self.ensure_one()
        self.check_access('read')
        doc = self.order_id or self.move_id
        doc.check_access('read')
        return {
            'type': 'ir.actions.act_window',
            'res_model': doc._name, 'res_id': doc.id,
            'views': [(False, 'form')], 'target': 'current',
            'context': {'create': False, 'edit': False, 'delete': False},
        }

    @property
    def _table_query(self):
        """Construye el desglose con los mismos importes asignados del resumen.

        Los IDs negativos identifican órdenes. La fórmula de los positivos
        combina factura/NC y contacto para distinguir documentos compartidos.
        Las NC solo se descuentan de una factura concreta si reversed_entry_id
        identifica esa factura; en el resumen cuentan también los enlaces directos.
        """
        return SQL("""
            %s,
            credits AS (
                SELECT partner_id, reversed_entry_id, SUM(amount) AS credit
                FROM amounts WHERE move_type='out_refund'
                GROUP BY partner_id, reversed_entry_id
            )
            SELECT -so.id AS id, c.partner_id AS report_id, o.state AS kind,
                   so.name AS reference, so.date_order::date AS date,
                   so.client_order_ref AS source, c.currency_id,
                   o.amount_total AS amount, 0 AS credit, o.amount_total AS net,
                   so.id AS order_id, NULL::integer AS move_id
            FROM marketing_contacts c
            JOIN commercial_orders o ON o.partner_id=c.partner_id
            JOIN sale_order so ON so.id=o.order_id
            UNION ALL
            SELECT (a.move_id::bigint + a.partner_id) *
                   (a.move_id::bigint + a.partner_id + 1) / 2 + a.partner_id AS id,
                   c.partner_id, a.move_type, m.name, m.invoice_date,
                   COALESCE(original.name, m.invoice_origin), c.currency_id,
                   a.amount, COALESCE(cr.credit, 0),
                   a.amount - COALESCE(cr.credit, 0), NULL::integer, m.id
            FROM marketing_contacts c
            JOIN amounts a ON a.partner_id=c.partner_id
            JOIN account_move m ON m.id=a.move_id
            LEFT JOIN account_move original ON original.id=a.reversed_entry_id
                AND original.id IN (SELECT move_id FROM posted_moves)
                AND original.company_id=c.company_id
            LEFT JOIN credits cr ON cr.partner_id=c.partner_id
                AND cr.reversed_entry_id=a.move_id
        """, self.env['soles.marketing.report']._document_ctes())
