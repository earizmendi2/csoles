"""Resumen por cliente MKT y documentos de detalle obtenidos por consulta SQL.

Ambos modelos comparten las reglas de selección y reparto de importes para que
los totales del listado coincidan con el desglose de cada cliente.
"""

from math import isqrt

from odoo import api, fields, models
from odoo.tools import SQL


# Solo se aceptan marcadores internos, nunca instrucciones SQL del contexto RPC.
_CONTACTS_ONLY = object()
_ORDERS_ONLY = object()
_QUOTATION_STATES = ('draft', 'sent')
_COMMERCIAL_STATES = _QUOTATION_STATES + ('sale',)
_CONTACT_FIELDS = {'id', 'partner_id', 'user_id', 'customer_origin', 'company_id', 'currency_id'}


class _ContactScope:
    """Limita una consulta ORM sin poner el objeto SQL no hashable en el contexto."""

    def __init__(self, condition):
        self.condition = condition


def _contact_domain(domain):
    return all(
        term in ('&', '|', '!') if isinstance(term, str)
        else isinstance(term[0], str) and term[0].split('.')[0] in _CONTACT_FIELDS
        for term in domain
    )


def _required_ids(domain, field):
    """Solo restricciones obligatorias. Ante OR o NOT se conserva la consulta general."""
    if any(op in domain for op in ('|', '!')):
        return ()
    for term in domain:
        if isinstance(term, str) or term[0] != field:
            continue
        _, op, value = term
        values = [value] if op == '=' else value if op == 'in' else None
        if isinstance(values, (list, tuple)) and all(type(i) is int and i for i in values):
            return tuple(values)
    return ()


def _scope(records, ids):
    if ids:
        return records.with_context(_mkt_contacts=_ContactScope(SQL('partner.id IN %s', ids)))
    return records


class SolesMarketingReport(models.Model):
    """Una fila por contacto activo de Marketing en la compañía actual."""

    _name = 'soles.marketing.report'

    _description = 'Datos de Marketing'

    # Los registros proceden de _table_query; no se crea una tabla de resultados.
    _auto = False

    _rec_name = 'partner_id'

    _order = 'partner_id asc, id asc'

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
        domain=[('kind', 'in', _QUOTATION_STATES)], readonly=True,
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
        title, kinds = {
            'quotation': ('Cotizaciones', _QUOTATION_STATES),
            'sale': ('Órdenes de venta', ('sale',)),
            'invoice': ('Facturas', ('out_invoice',)),
            'credit_note': ('Notas de crédito', ('out_refund',)),
        }[key]
        return {
            'name': title, 'type': 'ir.actions.act_window',
            'res_model': 'soles.marketing.document', 'view_mode': 'list',
            'domain': [('report_id', '=', self.id), ('kind', 'in', kinds)],
        }

    def _can_page_contacts(self, domain):
        # Una regla adicional sobre importes también exige calcular antes de paginar.
        return _contact_domain(domain) and _contact_domain(
            self.env['ir.rule']._compute_domain(self._name, 'read') or []
        )

    @api.model
    @api.readonly
    def search_count(self, domain, limit=None):
        report = self
        if self._can_page_contacts(domain):
            report = self.with_context(_mkt_mode=_CONTACTS_ONLY)
        return super(SolesMarketingReport, report).search_count(domain, limit=limit)

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None):
        report = self
        ids = _required_ids(domain, 'id') or _required_ids(domain, 'partner_id')
        if ids:
            report = _scope(self, ids)
        elif limit and order and self._can_page_contacts(domain):
            fields_ordered = {part.split()[0] for part in order.split(',') if part.strip()}
            if not fields_ordered <= _CONTACT_FIELDS:
                return super()._search(domain, offset, limit, order)
            # La subconsulta conserva orden relacional, reglas y filtros del ORM.
            # El desempate estable evita saltos entre páginas con nombres iguales.
            if 'id' not in fields_ordered:
                order += ', id asc'
            light = self.with_context(_mkt_mode=_CONTACTS_ONLY)
            page = super(SolesMarketingReport, light)._search(domain, offset, limit, order)
            scope = _ContactScope(SQL('partner.id IN (%s)', page.select()))
            report = self.with_context(_mkt_contacts=scope)
            offset = 0
        return super(SolesMarketingReport, report)._search(domain, offset, limit, order)

    def _contact_ctes(self):
        partners = self.env['res.partner']
        contacts = partners._search(partners._get_soles_mkt_domain())
        scope = self.env.context.get('_mkt_contacts')
        return SQL("""
            WITH report_parameters AS (
                SELECT %s::integer AS company_id, %s::integer AS currency_id
            ),
            marketing_contacts AS MATERIALIZED (
                SELECT partner.id AS partner_id, partner.x_studio_origen_de_cliente AS origin,
                       partner.user_id, params.company_id, params.currency_id
                FROM res_partner partner CROSS JOIN report_parameters params
                WHERE partner.active IS TRUE AND partner.id IN (%s)
                  AND partner.x_studio_origen_de_cliente = 'MKT'
                  AND (partner.company_id IS NULL OR partner.company_id = params.company_id)
                  AND (%s)
            )
        """, self.env.company.id, self.env.ref('base.USD').id, contacts.select(),
            scope.condition if isinstance(scope, _ContactScope) else SQL('TRUE'))

    def _visible_ids(self, model):
        records = self.env[model]
        if not records.has_access('read'):
            return SQL('SELECT NULL::integer WHERE FALSE')
        return records._search([('company_id', '=', self.env.company.id)]).select()

    def _order_ctes(self, order_ids=()):
        return SQL("""
            %s,
            commercial_orders AS MATERIALIZED (
                SELECT so.id AS order_id, so.partner_id, so.state, so.invoice_status,
                       so.amount_total, so.name, so.date_order, so.client_order_ref
                FROM sale_order so
                JOIN marketing_contacts c ON c.partner_id = so.partner_id
                WHERE so.company_id = c.company_id AND so.currency_id = c.currency_id
                  AND so.state IN ('draft', 'sent', 'sale') AND so.id IN (%s)
                  AND (%s)
            )
        """, self._contact_ctes(), self._visible_ids('sale.order'),
            SQL('so.id IN %s', order_ids) if order_ids else SQL('TRUE'))

    def _document_ctes(self):
        """Repartir solo documentos vinculados, conservando todas sus órdenes."""
        return SQL("""
            %s,
            -- LEFT JOIN conserva las líneas sin factura para detectar cobertura parcial.
            linked_lines AS MATERIALIZED (
                SELECT line.id AS order_line_id, line.order_id, orders.partner_id,
                       orders.invoice_status, line.display_type, line.is_downpayment,
                       line.product_uom_qty, line.product_uom,
                       ml.move_id, ml.product_uom_id, ml.quantity
                FROM commercial_orders orders
                JOIN sale_order_line line ON line.order_id = orders.order_id
                LEFT JOIN sale_order_line_invoice_rel rel ON rel.order_line_id = line.id
                LEFT JOIN account_move_line ml ON ml.id = rel.invoice_line_id
                WHERE orders.state = 'sale'
            ),
            linked_move_ids AS (
                SELECT DISTINCT move_id FROM linked_lines WHERE move_id IS NOT NULL
            ),
            candidate_moves AS (
                SELECT move_id FROM linked_move_ids
                UNION
                SELECT refund.id FROM account_move refund
                JOIN linked_move_ids link ON link.move_id = refund.reversed_entry_id
                WHERE refund.move_type = 'out_refund'
            ),
            -- Permite al planificador aplicar el filtro de IDs en cada referencia.
            posted_moves AS NOT MATERIALIZED (
                SELECT m.id AS move_id, m.move_type, m.reversed_entry_id, m.amount_total
                FROM account_move m CROSS JOIN report_parameters params
                WHERE m.company_id = params.company_id AND m.currency_id = params.currency_id
                  AND m.state = 'posted' AND m.move_type IN ('out_invoice', 'out_refund')
                  AND m.id IN (%s)
            ),
            -- Cobertura, reparto y totales reutilizan este conjunto acotado.
            relevant_posted_moves AS MATERIALIZED (
                SELECT m.* FROM posted_moves m JOIN candidate_moves c ON c.move_id = m.move_id
            ),
            -- Solo las órdenes que Odoo no marca como facturadas necesitan
            -- reconstruir la cobertura original tras una posible devolución.
            original_line_quantities AS (
                SELECT order_id, partner_id, order_line_id, product_uom_qty,
                       COALESCE(SUM(quantity) FILTER (
                           WHERE product_uom_id = product_uom
                             AND move_id IN (
                                 SELECT move_id FROM relevant_posted_moves
                                 WHERE move_type = 'out_invoice'
                             )
                       ), 0) AS quantity
                FROM linked_lines
                WHERE (invoice_status IS NULL OR invoice_status <> 'invoiced')
                  AND display_type IS NULL AND is_downpayment IS NOT TRUE
                  AND product_uom_qty > 0
                GROUP BY order_id, partner_id, order_line_id, product_uom_qty
            ),
            -- Los conjuntos son disjuntos. No se vuelve a cruzar cada línea
            -- con todas las cantidades agregadas para decidir si está cubierta.
            invoiced_orders AS MATERIALIZED (
                SELECT order_id, partner_id FROM commercial_orders
                WHERE state = 'sale' AND invoice_status = 'invoiced'
                UNION ALL
                SELECT order_id, partner_id FROM original_line_quantities
                GROUP BY order_id, partner_id
                HAVING COUNT(*) FILTER (WHERE product_uom_qty > quantity) = 0
            ),

            -- Un enlace por línea y orden. El denominador incluye las órdenes
            -- fuera de la página y ajenas a Marketing para evitar inflar importes.
            invoice_order_links AS (
                SELECT DISTINCT m.move_id, aml.id AS invoice_line_id, sol.order_id,
                       ABS(COALESCE(aml.price_total, 0)) AS line_amount
                FROM relevant_posted_moves m
                JOIN account_move_line aml ON aml.move_id = m.move_id
                JOIN sale_order_line_invoice_rel rel ON rel.invoice_line_id = aml.id
                JOIN sale_order_line sol ON sol.id = rel.order_line_id
                WHERE aml.display_type = 'product'
            ),
            invoice_line_weights AS (
                SELECT move_id, order_id,
                       line_amount / COUNT(*) OVER (PARTITION BY move_id, invoice_line_id)
                           AS allocated_amount
                FROM invoice_order_links
            ),
            invoice_order_weights AS (
                SELECT move_id, order_id, SUM(allocated_amount) AS order_weight
                FROM invoice_line_weights GROUP BY move_id, order_id
            ),
            direct_allocations AS (
                SELECT move_id, order_id,
                       CASE WHEN SUM(order_weight) OVER doc > 0
                            THEN order_weight / SUM(order_weight) OVER doc
                            ELSE 1.0 / COUNT(*) OVER doc
                       END AS allocation_ratio
                FROM invoice_order_weights
                WINDOW doc AS (PARTITION BY move_id)
            ),
            -- Una NC sin enlaces propios hereda el reparto original.
            reversed_allocations AS (
                SELECT refund.move_id, original.order_id, original.allocation_ratio
                FROM relevant_posted_moves refund
                JOIN direct_allocations original ON original.move_id = refund.reversed_entry_id
                WHERE refund.move_type = 'out_refund'
                  AND NOT EXISTS (
                      SELECT 1 FROM direct_allocations d WHERE d.move_id = refund.move_id
                  )
            ),
            all_allocations AS (
                SELECT move_id, order_id, allocation_ratio FROM direct_allocations
                UNION ALL
                SELECT move_id, order_id, allocation_ratio FROM reversed_allocations
            ),

            -- Aplica el reparto al total con impuestos y filtra órdenes facturadas.
            -- Agrupa antes de contar: varias órdenes del cliente no duplican factura.
            -- El redondeo se hace por documento y contacto, a dos decimales.
            amounts AS (
                SELECT o.partner_id, m.move_id, m.move_type, m.reversed_entry_id,
                       ROUND(SUM(m.amount_total * a.allocation_ratio), 2) AS amount
                FROM all_allocations a
                JOIN relevant_posted_moves m ON m.move_id = a.move_id
                JOIN invoiced_orders o ON o.order_id = a.order_id
                GROUP BY o.partner_id, m.move_id, m.move_type, m.reversed_entry_id
            )
            """, self._order_ctes(), self._visible_ids('account.move'))

    @property
    def _table_query(self):
        """Une los totales a los contactos, incluidos aquellos sin documentos.

        LEFT JOIN conserva esos contactos y COALESCE sustituye importes ausentes
        por cero. El ID del contacto identifica de forma estable la fila.
        """
        if self.env.context.get('_mkt_mode') is _CONTACTS_ONLY:
            return self._contact_query()
        return SQL("""
            %s,
            order_summary AS MATERIALIZED (
                SELECT partner_id,
                       COUNT(*) FILTER (WHERE state IN ('draft', 'sent')) AS quotation_count,
                       SUM(amount_total) FILTER (WHERE state IN ('draft', 'sent')) AS quotation_amount,
                       COUNT(*) FILTER (WHERE state='sale') AS sale_count,
                       SUM(amount_total) FILTER (WHERE state='sale') AS sale_amount
                FROM commercial_orders GROUP BY partner_id
            ),
            invoice_summary AS MATERIALIZED (
                SELECT partner_id,
                       COUNT(*) FILTER (WHERE move_type='out_invoice') AS invoice_count,
                       COUNT(*) FILTER (WHERE move_type='out_refund') AS credit_note_count,
                       SUM(amount) FILTER (WHERE move_type='out_invoice') AS invoiced_amount,
                       SUM(amount) FILTER (WHERE move_type='out_refund') AS credit_note_amount
                FROM amounts GROUP BY partner_id
            )
            SELECT c.partner_id AS id, c.partner_id, c.origin AS customer_origin,
                   c.user_id, c.company_id, c.currency_id,
                   COALESCE(o.quotation_count, 0)::integer AS quotation_count,
                   COALESCE(o.quotation_amount, 0) AS quotation_amount,
                   COALESCE(o.sale_count, 0)::integer AS sale_count,
                   COALESCE(o.sale_amount, 0) AS sale_amount,
                   COALESCE(i.invoice_count, 0) AS invoice_count,
                   COALESCE(i.credit_note_count, 0) AS credit_note_count,
                   COALESCE(i.invoiced_amount, 0) AS invoiced_amount,
                   COALESCE(i.credit_note_amount, 0) AS credit_note_amount,
                   COALESCE(i.invoiced_amount, 0) - COALESCE(i.credit_note_amount, 0)
                       AS net_invoiced_amount
            FROM marketing_contacts c
            LEFT JOIN order_summary o ON o.partner_id = c.partner_id
            LEFT JOIN invoice_summary i ON i.partner_id = c.partner_id
        """, self._document_ctes())

    def _contact_query(self):
        """La página y el conteo leen las columnas visibles en una sola búsqueda ORM."""
        partners = self.env['res.partner']
        visible = partners._search(partners._get_soles_mkt_domain())
        columns = ('id', 'x_studio_origen_de_cliente', 'user_id', 'company_id', 'active')
        source = visible.select(*(SQL.identifier(partners._table, field) for field in columns))
        company = self.env.company.id
        return SQL("""
            SELECT p.id, p.id AS partner_id, p.x_studio_origen_de_cliente AS customer_origin,
                   p.user_id, %s::integer AS company_id, %s::integer AS currency_id
            FROM (%s) AS p
            WHERE p.active IS TRUE AND (p.company_id IS NULL OR p.company_id = %s)
        """, company, self.env.ref('base.USD').id, source, company)


def _document_partner(document_id):
    diagonal = (isqrt(8 * document_id + 1) - 1) // 2
    return document_id - diagonal * (diagonal + 1) // 2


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

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None):
        ids = _required_ids(domain, 'id')
        partners = _required_ids(domain, 'report_id')
        if not partners and ids and all(i > 0 for i in ids):
            # Inversa exacta del ID triangular generado abajo, sin punto flotante.
            partners = tuple(_document_partner(i) for i in ids)
        documents = _scope(self, partners)
        order_ids = tuple(-i for i in ids) if all(i < 0 for i in ids) else ()
        commercial = bool(order_ids)
        if '|' not in domain and '!' not in domain:
            commercial = commercial or any(
                not isinstance(term, str) and term[0] == 'kind' and (
                    (term[1] == '=' and term[2] in _COMMERCIAL_STATES)
                    or (term[1] == 'in' and isinstance(term[2], (tuple, list))
                        and all(state in _COMMERCIAL_STATES for state in term[2]))
                )
                for term in domain
            )
        if commercial:
            documents = documents.with_context(_mkt_mode=_ORDERS_ONLY, _mkt_orders=order_ids)
        return super(SolesMarketingDocument, documents)._search(domain, offset, limit, order)

    def _order_rows(self):
        return SQL("""
            SELECT -o.order_id AS id, c.partner_id AS report_id, o.state AS kind,
                   o.name AS reference, o.date_order::date AS date,
                   o.client_order_ref AS source, c.currency_id,
                   o.amount_total AS amount, 0 AS credit, o.amount_total AS net,
                   o.order_id, NULL::integer AS move_id
            FROM marketing_contacts c
            JOIN commercial_orders o ON o.partner_id=c.partner_id
        """)

    @property
    def _table_query(self):
        """Las órdenes usan IDs negativos. Facturas y NC combinan documento y contacto."""
        report = self.env['soles.marketing.report']
        if self.env.context.get('_mkt_mode') is _ORDERS_ONLY:
            orders = report._order_ctes(self.env.context['_mkt_orders'])
            return SQL("%s %s", orders, self._order_rows())
        return self._all_rows()

    def _all_rows(self):
        report = self.env['soles.marketing.report']
        return SQL("""
            %s,
            credits AS (
                SELECT partner_id, reversed_entry_id, SUM(amount) AS credit
                FROM amounts WHERE move_type='out_refund'
                GROUP BY partner_id, reversed_entry_id
            )
            %s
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
        """, report._document_ctes(), self._order_rows())
