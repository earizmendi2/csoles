"""Validación local del SQL con datos simulados; no carga Odoo ni PostgreSQL.

Extrae las consultas del código y adapta sus casts para ejecutarlas en SQLite.
También detecta definiciones duplicadas que Python sobrescribiría tras un merge.
Ejecutar desde el repositorio: python tools/validate_report_sql.py.
"""

import ast
import csv
from pathlib import Path
import re
import sqlite3
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]


def templates():
    """Lee las plantillas SQL por clase y método sin importar los modelos de Odoo."""
    tree = ast.parse((ROOT / 'models/marketing_report.py').read_text('utf-8'))
    result = {}
    for cls in tree.body:
        if isinstance(cls, ast.ClassDef):
            for method in cls.body:
                if isinstance(method, ast.FunctionDef):
                    for node in ast.walk(method):
                        if (isinstance(node, ast.Return)
                                and isinstance(node.value, ast.Call)
                                and isinstance(node.value.func, ast.Name)
                                and node.value.func.id == 'SQL'):
                            result[cls.name, method.name] = node.value.args[0].value
    return result


class ReportSQLChecks(unittest.TestCase):
    def test_external_ids_have_no_whitespace(self):
        """Comprueba IDs y referencias; los nombres visibles sí admiten espacios."""
        checked = 0

        def check(value, location):
            nonlocal checked
            with self.subTest(location=location, identifier=value):
                self.assertTrue(value, 'El identificador no debe estar vacío')
                self.assertIsNone(re.search(r'\s', value), 'ID externo con espacios')
            checked += 1

        for folder in ('views', 'security'):
            for path in (ROOT / folder).glob('*.xml'):
                for element in ET.parse(path).iter():
                    for key in ('id', 'ref', 'action', 'parent', 'groups'):
                        if key in element.attrib:
                            for value in element.get(key).split(','):
                                check(value, f'{path.name}: {element.tag}@{key}')
                    expression = element.get('eval', '')
                    for match in re.finditer(r"\bref\(\s*(['\"])(.*?)\1\s*\)", expression):
                        check(match[2], f'{path.name}: eval/ref')
        for path in (ROOT / 'security').glob('*.csv'):
            with path.open(encoding='utf-8', newline='') as stream:
                for line, row in enumerate(csv.DictReader(stream), start=2):
                    for key, value in row.items():
                        if key == 'id' or key.endswith(':id'):
                            check(value, f'{path.name}:{line}: {key}')
        self.assertGreater(checked, 0)

    def test_xml_model_names_match_python(self):
        """Odoo conserva espacios en campos char: validar el valor exacto del XML."""
        declared_models = set()
        for path in (ROOT / 'models').glob('*.py'):
            for node in ast.walk(ast.parse(path.read_text('utf-8'))):
                if isinstance(node, ast.Assign):
                    if any(isinstance(target, ast.Name) and target.id == '_name'
                           for target in node.targets):
                        declared_models.add(ast.literal_eval(node.value))
        checked = 0
        for path in (ROOT / 'views').glob('*.xml'):
            for field in ET.parse(path).iter('field'):
                if field.get('name') in ('model', 'res_model'):
                    with self.subTest(file=path.name, field=field.get('name')):
                        self.assertIn(field.text, declared_models)
                    checked += 1
        self.assertGreater(checked, 0)

    def test_xml_technical_values_have_no_surrounding_whitespace(self):
        """Evita nombres de modelo, modos de vista y destinos con espacios extra."""
        for folder in ('views', 'security'):
            for path in (ROOT / folder).glob('*.xml'):
                for field in ET.parse(path).iter('field'):
                    if field.get('name') in ('model', 'res_model', 'view_mode', 'target'):
                        with self.subTest(file=path.name, field=field.get('name')):
                            self.assertIsNotNone(field.text)
                            self.assertEqual(field.text, field.text.strip())

    def test_model_definitions_are_unique(self):
        """Catch merge leftovers that Python silently replaces in a class."""
        for path in sorted((ROOT / 'models').glob('*.py')):
            tree = ast.parse(path.read_text('utf-8'), filename=str(path))
            for cls in ast.walk(tree):
                if not isinstance(cls, ast.ClassDef):
                    continue
                seen = {}
                for member in cls.body:
                    names = []
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        names = [member.name]
                    elif isinstance(member, ast.Assign):
                        names = [target.id for target in member.targets
                                 if isinstance(target, ast.Name)]
                    elif isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name):
                        names = [member.target.id]
                    for name in names:
                        with self.subTest(file=path.name, model=cls.name, member=name):
                            self.assertNotIn(
                                name, seen,
                                f'{path.name}:{member.lineno}: {cls.name}.{name} '
                                f'is already defined at line {seen.get(name)}',
                            )
                        seen[name] = member.lineno

    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.sql = templates()
        self.visible_orders = 'SELECT id FROM sale_order'
        self.visible_moves = 'SELECT id FROM account_move'
        self.db.executescript('''
            CREATE TABLE res_partner(
                id INTEGER, x_studio_origen_de_cliente, user_id, active, company_id);
            INSERT INTO res_partner VALUES
                (1,'MKT',1,1,1), (2,'MKT',1,1,1), (3,'OTHER',1,1,1),
                (4,'MKT',1,0,1), (5,'MKT',1,1,2);
            CREATE TABLE sale_order(
                id INTEGER, partner_id, state, invoice_status, amount_total REAL,
                company_id, currency_id, name, date_order, client_order_ref);
            CREATE TABLE account_move(
                id INTEGER, company_id, currency_id, state, move_type,
                reversed_entry_id, amount_total REAL, name, invoice_date, invoice_origin);
            CREATE TABLE account_move_line(
                id INTEGER, move_id, price_total REAL, display_type, quantity REAL,
                product_uom_id);
            CREATE TABLE sale_order_line(
                id INTEGER, order_id, display_type, is_downpayment,
                product_uom_qty REAL, product_uom);
            CREATE TABLE sale_order_line_invoice_rel(order_line_id, invoice_line_id);
        ''')

    def order(self, order_id, partner=1, state='sale', status='invoiced', amount=100,
              company=1, currency=1):
        self.db.execute('INSERT INTO sale_order VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (order_id, partner, state, status, amount, company, currency,
                         f'S{order_id}', '2026-12-01', None))
        self.db.execute('INSERT INTO sale_order_line VALUES (?,?,NULL,0,1,1)',
                        (order_id, order_id))

    def move(self, move_id, amount=100, kind='out_invoice', original=None,
             state='posted'):
        self.db.execute('INSERT INTO account_move VALUES (?,1,1,?,?,?,?,?,?,?)',
                        (move_id, state, kind, original, amount, f'F{move_id}',
                         '2026-12-02', 'S1'))

    def link(self, line_id, move_id, order_id, amount=100, quantity=1):
        self.db.execute("INSERT INTO account_move_line VALUES (?,?,?,'product',?,1)",
                        (line_id, move_id, amount, quantity))
        self.db.execute('INSERT INTO sale_order_line_invoice_rel VALUES (?,?)',
                        (order_id, line_id))

    def contact_page(self):
        visible = "SELECT * FROM res_partner WHERE x_studio_origen_de_cliente='MKT'"
        return self.sql['SolesMarketingReport', '_contact_query'] % ('1', '1', visible, '1')

    def rows(self, detail=False, scope='TRUE', orders_only=False, contacts_only=False):
        report = 'SolesMarketingReport'
        document = 'SolesMarketingDocument'
        contacts = self.sql[report, '_contact_ctes'] % (
            '1', '1', 'SELECT id FROM res_partner', scope)
        orders = self.sql[report, '_order_ctes'] % (contacts, self.visible_orders, 'TRUE')
        order_rows = self.sql[document, '_order_rows']
        if contacts_only:
            sql = self.contact_page()
        elif orders_only:
            sql = orders + order_rows
        else:
            ctes = self.sql[report, '_document_ctes'] % (orders, self.visible_moves)
            if detail:
                sql = self.sql[document, '_all_rows'] % (ctes, order_rows)
            else:
                sql = self.sql[report, '_table_query'] % ctes
        sql = re.sub(r'::(integer|date|bigint|varchar)', '', sql)
        return [dict(row) for row in self.db.execute(sql)]

    def summary(self):
        return next(row for row in self.rows() if row['partner_id'] == 1)

    def assert_reconciles(self):
        """Comprueba por contacto que contadores e importes coincidan con el detalle."""
        docs = self.rows(detail=True)
        for row in self.rows():
            own = [doc for doc in docs if doc['report_id'] == row['id']]
            for kinds, count, amount in (
                (('draft', 'sent'), 'quotation_count', 'quotation_amount'),
                (('sale',), 'sale_count', 'sale_amount'),
                (('out_invoice',), 'invoice_count', 'invoiced_amount'),
                (('out_refund',), 'credit_note_count', 'credit_note_amount'),
            ):
                selected = [doc for doc in own if doc['kind'] in kinds]
                self.assertEqual(row[count], len(selected))
                self.assertAlmostEqual(row[amount], sum(doc['amount'] for doc in selected))
            self.assertAlmostEqual(row['net_invoiced_amount'],
                                   row['invoiced_amount'] - row['credit_note_amount'])
        self.assertEqual(len({doc['id'] for doc in docs}), len(docs))

    def test_page_matches_global_shared_invoice_and_refund(self):
        self.order(1, partner=1)
        self.order(2, partner=2)
        self.move(1, amount=400)
        self.link(1, 1, 1, amount=100)
        self.link(2, 1, 2, amount=300)
        self.move(2, amount=40, kind='out_refund', original=1)
        for partner in (1, 2):
            for detail in (True, False):
                field = 'report_id' if detail else 'partner_id'
                expected = [r for r in self.rows(detail) if r[field] == partner]
                page = self.rows(detail, scope=f'partner.id IN (SELECT {partner})')
                self.assertCountEqual(page, expected)
        self.assertEqual(self.summary()['net_invoiced_amount'], 90)

    def test_commercial_path_without_accounting_tables(self):
        self.order(1, state='sent')
        self.order(2, partner=2)
        expected = self.rows(detail=True)
        self.db.executescript('DROP TABLE account_move; DROP TABLE account_move_line;')
        self.assertCountEqual(self.rows(orders_only=True), expected)
        self.assertEqual(len(self.rows(orders_only=True, scope='partner.id=1')), 1)

    def test_contacts_without_sales_or_accounting_tables(self):
        self.db.executescript('DROP TABLE sale_order; DROP TABLE account_move;')
        self.assertEqual({r['id'] for r in self.rows(contacts_only=True)}, {1, 2})

    def test_second_page_with_embedded_contact_query(self):
        self.order(1)
        self.order(2, partner=2, amount=270)
        self.move(1, amount=270)
        self.link(1, 1, 2, amount=270)
        page = self.contact_page()
        scope = f'partner.id IN (SELECT id FROM ({page}) AS r ORDER BY id LIMIT 1 OFFSET 1)'
        expected = sorted(self.rows(), key=lambda r: r['id'])[1:]
        self.assertEqual(self.rows(scope=scope), expected)
        self.assertEqual(expected[0]['net_invoiced_amount'], 270)

    def test_refund_direct_link_on_another_page(self):
        self.order(1)
        self.order(2, partner=2)
        self.move(1, amount=100)
        self.link(1, 1, 1)
        self.move(2, amount=20, kind='out_refund', original=1)
        self.link(2, 2, 2, amount=20)
        first, second = [self.rows(scope=f'partner.id={i}')[0] for i in (1, 2)]
        self.assertEqual(first['credit_note_amount'], 0)
        self.assertEqual(second['credit_note_amount'], 20)
        self.assertCountEqual([first, second], self.rows())

    def test_empty_contacts_and_filters(self):
        self.assertEqual([r['id'] for r in self.rows()], [1, 2])
        self.assertEqual(self.summary()['invoice_count'], 0)
        self.assert_reconciles()

    def test_order_states_company_and_currency(self):
        self.order(1, state='sent', amount=500)
        self.order(2, amount=200)
        self.order(3, state='draft', amount=125)
        self.order(4, state='cancel')
        self.order(5, company=2)
        self.order(6, currency=2)
        row = self.summary()
        self.assertEqual((row['quotation_count'], row['quotation_amount']), (2, 625))
        self.assertEqual((row['sale_count'], row['sale_amount']), (1, 200))
        self.assert_reconciles()

    def test_refund_keeps_original_invoice(self):
        self.order(1, status='to invoice')
        self.move(1)
        self.link(1, 1, 1)
        self.move(2, amount=20, kind='out_refund', original=1)
        row = self.summary()
        self.assertEqual((row['invoiced_amount'], row['credit_note_amount'],
                          row['net_invoiced_amount']), (100, 20, 80))
        invoice = next(d for d in self.rows(True) if d['kind'] == 'out_invoice')
        self.assertEqual((invoice['credit'], invoice['net']), (20, 80))
        self.assert_reconciles()

    def test_direct_refund_without_reversal_link(self):
        self.order(1, status='to invoice')
        self.move(1)
        self.link(1, 1, 1)
        self.move(2, amount=25, kind='out_refund')
        self.link(2, 2, 1, amount=25, quantity=0.25)
        self.assertEqual(self.summary()['net_invoiced_amount'], 75)
        self.assert_reconciles()

    def test_partial_invoice_excluded(self):
        self.order(1, status='to invoice')
        self.move(1, amount=50)
        self.link(1, 1, 1, amount=50, quantity=0.5)
        self.assertEqual(self.summary()['invoice_count'], 0)
        self.assert_reconciles()

    def test_grouped_invoice_and_refund(self):
        self.order(1)
        self.order(2, amount=200)
        self.order(3, partner=2, amount=300)
        self.move(1, amount=600)
        self.link(1, 1, 1, amount=100)
        self.link(2, 1, 2, amount=200)
        self.link(3, 1, 3, amount=300)
        self.move(2, amount=60, kind='out_refund', original=1)
        for row in self.rows():
            self.assertEqual(row['invoice_count'], 1)
            self.assertEqual(row['credit_note_count'], 1)
            self.assertEqual(row['net_invoiced_amount'], 270)
        self.assert_reconciles()

    def test_shared_line_not_duplicated(self):
        self.order(1)
        self.order(2, partner=2)
        self.move(1)
        self.link(1, 1, 1)
        self.db.execute('INSERT INTO sale_order_line_invoice_rel VALUES (2,1)')
        self.assertEqual(sum(r['invoiced_amount'] for r in self.rows()), 100)
        self.assert_reconciles()

    def test_invoice_shared_with_non_marketing_contact(self):
        self.order(1, amount=100)
        self.order(2, partner=3, amount=900)
        self.move(1, amount=1000)
        self.link(1, 1, 1, amount=100)
        self.link(2, 1, 2, amount=900)
        self.move(2, amount=100, kind='out_refund', original=1)
        row = self.summary()
        self.assertEqual((row['invoiced_amount'], row['credit_note_amount'],
                          row['net_invoiced_amount']), (100, 10, 90))
        self.assert_reconciles()

    def test_refund_direct_links_take_priority_over_original(self):
        self.order(1)
        self.order(2, partner=3)
        self.move(1, amount=200)
        self.link(1, 1, 1)
        self.link(2, 1, 2)
        self.move(2, amount=50, kind='out_refund', original=1)
        self.link(3, 2, 2, amount=50, quantity=0.5)
        self.assertEqual(self.summary()['invoiced_amount'], 100)
        self.assertEqual(self.summary()['credit_note_amount'], 0)
        self.assert_reconciles()

    def test_full_coverage_requires_every_product_line(self):
        self.order(1, status='to invoice')
        self.db.execute('INSERT INTO sale_order_line VALUES (2,1,NULL,0,1,1)')
        self.move(1)
        self.link(1, 1, 1, amount=50)
        self.assertEqual(self.summary()['invoice_count'], 0)
        self.link(2, 1, 2, amount=50)
        self.assertEqual(self.summary()['invoice_count'], 1)
        self.assertEqual(self.summary()['invoiced_amount'], 100)
        self.assert_reconciles()

    def test_split_coverage_uses_only_visible_posted_quantities(self):
        self.order(1, status=None)
        self.move(1, amount=40)
        self.move(2, amount=60)
        self.move(3, state='draft')
        self.link(1, 1, 1, amount=40, quantity=0.4)
        self.link(2, 2, 1, amount=60, quantity=0.6)
        self.link(3, 3, 1)
        self.assertEqual(self.summary()['invoiced_amount'], 100)
        self.assert_reconciles()
        self.visible_moves = 'SELECT id FROM account_move WHERE id <> 2'
        self.assertEqual(self.summary()['invoice_count'], 0)
        self.assert_reconciles()

    def test_coverage_respects_product_unit(self):
        self.order(1, status='to invoice')
        self.move(1)
        self.link(1, 1, 1)
        self.db.execute('UPDATE account_move_line SET product_uom_id=2')
        self.assertEqual(self.summary()['invoice_count'], 0)
        self.assert_reconciles()

    def test_refund_keeps_visible_manual_original_reference(self):
        self.order(1)
        self.move(1)
        self.move(2, amount=25, kind='out_refund', original=1)
        self.link(1, 2, 1, amount=25, quantity=0.25)
        refund = next(doc for doc in self.rows(True) if doc['kind'] == 'out_refund')
        self.assertEqual(refund['source'], 'F1')
        self.assertEqual(self.summary()['credit_note_amount'], 25)
        self.assert_reconciles()

    def test_refund_with_nullable_downpayment_flag(self):
        self.order(1, status='to invoice')
        self.db.execute('UPDATE sale_order_line SET is_downpayment=NULL')
        self.move(1)
        self.link(1, 1, 1)
        self.move(2, kind='out_refund', original=1)
        self.link(2, 2, 1)
        row = self.summary()
        self.assertEqual((row['invoiced_amount'], row['credit_note_amount']), (100, 100))
        self.assert_reconciles()
        self.db.execute('UPDATE sale_order_line SET is_downpayment=1')
        self.assertEqual(self.summary()['invoice_count'], 0)

    def test_unposted_documents_excluded(self):
        self.order(1)
        self.move(1, state='draft')
        self.link(1, 1, 1)
        self.move(2, state='cancel')
        self.link(2, 2, 1)
        self.assertEqual(self.summary()['invoice_count'], 0)
        self.assert_reconciles()

    def test_hidden_orders_and_moves(self):
        self.order(1)
        self.move(1)
        self.link(1, 1, 1)
        self.visible_moves = 'SELECT NULL WHERE FALSE'
        self.assertEqual(self.summary()['invoiced_amount'], 0)
        self.assert_reconciles()
        self.visible_orders = 'SELECT NULL WHERE FALSE'
        self.assertEqual(self.summary()['sale_count'], 0)
        self.assert_reconciles()


if __name__ == '__main__':
    unittest.main(verbosity=2)
