from datetime import datetime, timedelta
from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

from ..services.biotime_client import BioTimeClient, to_utc


@tagged('post_install', '-at_install')
class TestBioTimeSync(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.employee = cls.env['hr.employee'].create({'name': 'Demo Employee', 'biotime_emp_code': 'DEMO001'})
        cls.config = cls.env['biotime.config'].create({
            'url': 'https://example.invalid/', 'username': 'demo', 'password': 'demo'})

    def test_utc_conversion(self):
        self.assertEqual(to_utc('2026-01-01 08:00:00', 'Asia/Bangkok'),
                         datetime(2026, 1, 1, 1))

    def test_sync_and_duplicate_across_midnight(self):
        items = [
            {'id': 10, 'terminal_sn': 'DEMO', 'emp_code': 'DEMO001',
             'punch_time': '2026-01-01 23:00:00', 'punch_state': '0'},
            {'id': 11, 'terminal_sn': 'DEMO', 'emp_code': 'DEMO001',
             'punch_time': '2026-01-02 07:00:00', 'punch_state': '1'},
        ]
        with patch.object(BioTimeClient, 'authenticate', return_value='mock'), patch.object(BioTimeClient, 'transactions', return_value=iter(reversed(items))):
            self.config.action_sync()
        att = self.env['hr.attendance'].search([('employee_id', '=', self.employee.id)])
        self.assertEqual(len(att), 1)
        self.assertEqual(att.check_in, datetime(2026, 1, 1, 16))
        self.assertEqual(att.check_out, datetime(2026, 1, 2, 0))
        with patch.object(BioTimeClient, 'authenticate', return_value='mock'), patch.object(BioTimeClient, 'transactions', return_value=iter(reversed(items))):
            self.config.action_sync()
        self.assertEqual(self.env['hr.attendance'].search_count([('employee_id', '=', self.employee.id)]), 1)

    def test_orphan_and_debounce(self):
        base = datetime(2026, 1, 1, 9)
        def punch(tx, minutes, state):
            return self.env['biotime.punch'].create({
                'tx_id': str(tx), 'terminal_sn': 'DEMO', 'employee_id': self.employee.id,
                'punch_time': base + timedelta(minutes=minutes), 'punch_state': state})
        orphan = punch(1, 0, '1')
        self.assertFalse(self.config._pair(orphan))
        self.assertEqual(orphan.state, 'unpaired')
        first = punch(2, 1, '0')
        self.assertTrue(self.config._pair(first))
        duplicate = punch(3, 2, '0')
        self.assertFalse(self.config._pair(duplicate))
        self.assertEqual(duplicate.state, 'ignored')

    def test_http_pagination_and_invalid_row(self):
        from unittest.mock import Mock
        items = [{'id': 20, 'emp_code': 'DEMO001', 'punch_state': 0,
                  'punch_time': '2026-01-01 08:00:00'}]
        pages = [{'token': 'fixture'}, {'data': items, 'next': 'page2'},
                 {'data': [{'id': 21}], 'next': None}]
        replies = [Mock(is_redirect=False, json=Mock(return_value=data)) for data in pages]
        with patch('requests.Session.request', side_effect=replies) as request:
            self.config.action_sync()
        self.assertEqual(request.call_args.kwargs['params']['page'], 2)
        self.assertEqual(self.config._get('jwt_token'), 'fixture')
        self.assertEqual(self.config._get('password'), 'demo')
        self.assertFalse(self.config.password)
        self.assertEqual(self.env['biotime.sync.log'].search([], limit=1).status, 'partial')

    def test_missed_checkout_and_overlap(self):
        self.env['hr.attendance'].create(dict(employee_id=self.employee.id,
                                              check_in=datetime(2026, 1, 1, 1)))
        rows = [dict(id=30, emp_code='DEMO001', punch_time='2026-01-02 08:00:00', punch_state='1')]
        with patch.object(BioTimeClient, 'authenticate', return_value='mock'), patch.object(
                BioTimeClient, 'transactions', return_value=rows):
            self.config.action_sync()
        self.assertEqual(self.env['biotime.punch'].search([('tx_id', '=', '30')]).state, 'unpaired')

    def test_constraint_keeps_raw_and_continues(self):
        self.env['hr.attendance'].create(dict(employee_id=self.employee.id,
                                              check_in=datetime(2026, 1, 1, 1),
                                              check_out=datetime(2026, 1, 1, 5)))
        rows = [dict(id=i, emp_code='DEMO001', punch_time=t, punch_state='0')
                for i, t in [(41, '2026-01-01 09:00:00'), (42, '2026-01-01 13:00:00')]]
        with patch.object(BioTimeClient, 'authenticate', return_value='mock'), patch.object(
                BioTimeClient, 'transactions', return_value=rows):
            self.config.action_sync()
        self.assertEqual(self.env['biotime.punch'].search([('tx_id', 'in', ['41', '42'])]).mapped('state'),
                         ['error', 'paired'])

    def test_adms_push_and_direct_pull(self):
        from ..controllers.adms import parse_adms_attlog
        from ..services.zk_device_client import ZKDeviceClient
        rows = parse_adms_attlog('DEMO001\t2026-01-03 08:00:00\t0\nDEMO001\t2026-01-03 17:00:00\t1\n', 'ADMS01')
        self.assertEqual(len(rows), 2)
        self.config.ingest_rows(rows)
        att = self.env['hr.attendance'].search([
            ('employee_id', '=', self.employee.id),
            ('check_in', '=', datetime(2026, 1, 3, 1)),
        ])
        self.assertEqual(len(att), 1)
        self.assertEqual(att.check_out, datetime(2026, 1, 3, 10))

        direct_cfg = self.env['biotime.config'].create({
            'name': 'Direct', 'sync_mode': 'direct', 'device_ip': '192.168.1.201',
            'company_id': self.env['res.company'].create({'name': 'Branch 2'}).id,
        })
        branch_emp = self.env['hr.employee'].create({
            'name': 'Branch Emp', 'biotime_emp_code': 'BR001', 'company_id': direct_cfg.company_id.id,
        })
        direct_rows = [
            {'id': '100', 'terminal_sn': 'ZK01', 'emp_code': 'BR001', 'punch_time': '2026-01-04 08:00:00', 'punch_state': '0'},
            {'id': '101', 'terminal_sn': 'ZK01', 'emp_code': 'BR001', 'punch_time': '2026-01-04 17:00:00', 'punch_state': '1'},
        ]
        with patch.object(ZKDeviceClient, 'transactions', return_value=iter(direct_rows)):
            direct_cfg.action_sync()
        self.assertEqual(self.env['hr.attendance'].search_count([('employee_id', '=', branch_emp.id)]), 1)
