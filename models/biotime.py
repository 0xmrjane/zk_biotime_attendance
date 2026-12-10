"""Raw transactions and recoverable attendance pairing."""
from datetime import timezone
from pytz import timezone as ZoneInfo, UnknownTimeZoneError as ZoneInfoNotFoundError, InvalidTimeError
from urllib.parse import urlsplit
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..services.biotime_client import BioTimeClient, BioTimeError, to_utc
from ..services.zk_device_client import ZKDeviceClient


PREFIX = 'zk_biotime_attendance.'


class Employee(models.Model):
    _inherit = 'hr.employee'

    biotime_emp_code = fields.Char(index=True, groups='hr.group_hr_user')


class Attendance(models.Model):
    _inherit = 'hr.attendance'

    checkin_punch_id = fields.Many2one('biotime.punch', readonly=True, copy=False)
    checkout_punch_id = fields.Many2one('biotime.punch', readonly=True, copy=False)


class Punch(models.Model):
    _name = 'biotime.punch'
    _description = 'BioTime raw transaction'
    _order = 'punch_time, id'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    tx_id = fields.Char(required=True, index=True, readonly=True)
    terminal_sn = fields.Char(readonly=True)
    emp_code = fields.Char(readonly=True)
    employee_id = fields.Many2one('hr.employee', readonly=True)
    punch_time = fields.Datetime(required=True, readonly=True)
    punch_state = fields.Char(readonly=True)
    state = fields.Selection([
        ('pending', 'Pending'), ('paired', 'Paired'), ('unpaired', 'Unpaired'),
        ('ignored', 'Ignored'), ('error', 'Error')], default='pending', required=True)
    error_message = fields.Text(readonly=True)

    # API id uniqueness scope needs validation on a live server. Never merge distinct
    # terminal records automatically on an unverified transaction identifier.
    _sql_constraints = [
        ('tx_terminal_unique', 'unique(company_id, tx_id, terminal_sn)', 'Duplicate BioTime transaction.'),
    ]


class SyncLog(models.Model):
    _name = 'biotime.sync.log'
    _description = 'BioTime synchronization run'
    _order = 'create_date desc'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    status = fields.Selection([('success', 'Success'), ('partial', 'Partial'), ('failed', 'Failed')], required=True)
    fetched = fields.Integer()
    paired = fields.Integer()
    errors = fields.Integer()
    details = fields.Text()


class Config(models.Model):
    _name = 'biotime.config'
    _description = 'BioTime connection'

    name = fields.Char(default='BioTime', required=True)
    sync_mode = fields.Selection([
        ('api', 'BioTime REST API'),
        ('adms', 'ADMS Push Receiver'),
        ('direct', 'Direct Device Pull (TCP/IP)'),
    ], default='api', required=True)
    url = fields.Char()
    device_ip = fields.Char(string='Device IP')
    device_port = fields.Integer(string='Device Port', default=4370)
    device_password = fields.Integer(string='Comm Key', default=0)
    username = fields.Char(compute='_read_login', inverse='_save_login')
    password = fields.Char(compute='_blank', inverse='_save_password')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    _sql_constraints = [('one_source', 'unique(company_id)', 'Use one server per company.')]

    def _key(self, key):
        return f'{PREFIX}{self.id}.{key}'

    def _get(self, key):
        return self.env['ir.config_parameter'].sudo().get_param(self._key(key))

    def _put(self, key, value):
        self.env['ir.config_parameter'].sudo().set_param(self._key(key), value)

    def _read_login(self):
        for rec in self:
            rec.username = rec._get('username') if rec.id else False

    def _blank(self):
        for rec in self:
            rec.password = False

    def _save_login(self):
        for rec in self:
            rec._put('username', rec.username)
            rec._reset_token()

    def _save_password(self):
        for rec in self:
            if rec.password:
                rec._put('password', rec.password)
                rec._reset_token()
        self.invalidate_recordset(['password'])

    def _reset_token(self):
        self._put('jwt_token', False)
        self._put('token_expires_at', False)

    def write(self, vals):
        if 'url' in vals or 'company_id' in vals:
            for rec in self:
                if vals.get('url', rec.url) != rec.url or vals.get('company_id', rec.company_id.id) != rec.company_id.id:
                    raise ValidationError('The server and company are fixed after creation.')
        return super().write(vals)

    @api.constrains('sync_mode', 'url', 'device_ip', 'source_timezone')
    def _validate_server(self):
        for rec in self:
            if rec.sync_mode == 'api':
                url = urlsplit(rec.url or '')
                if not url.hostname or url.username or url.query or url.fragment or not (
                    url.scheme == 'https' or (url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1'))):
                    raise ValidationError('Use HTTPS or a local HTTP server.')
            elif rec.sync_mode == 'direct' and not (rec.device_ip or '').strip():
                raise ValidationError('Device IP is required for Direct Device Pull mode.')
            try:
                ZoneInfo(rec.source_timezone)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValidationError('Unknown timezone.') from exc

    def _token(self, client):
        expiry = self._get('token_expires_at')
        token = self._get('jwt_token')
        if token and expiry and fields.Datetime.to_datetime(expiry) > fields.Datetime.now():
            return token
        token = client.authenticate()
        self._put('jwt_token', token)
        self._put('token_expires_at', fields.Datetime.to_string(fields.Datetime.now() + timedelta(minutes=4)))
        return token
    source_timezone = fields.Char(default='Asia/Bangkok', required=True)
    lookback_hours = fields.Integer(default=24, required=True)
    debounce_minutes = fields.Integer(default=2, required=True)
    max_shift_hours = fields.Integer(default=16, required=True)
    last_sync_at = fields.Datetime(readonly=True)

    @api.constrains('lookback_hours', 'debounce_minutes', 'max_shift_hours')
    def _check_limits(self):
        for rec in self:
            if rec.lookback_hours < 1 or rec.debounce_minutes < 0 or rec.max_shift_hours < 1:
                raise ValidationError('Invalid sync limits.')

    def _client(self):
        self.ensure_one()
        if self.sync_mode == 'direct':
            return ZKDeviceClient(self.device_ip, self.device_port, password=self.device_password,
                                  source_timezone=self.source_timezone)
        return BioTimeClient(self.url, self._get('username'), self._get('password'), self.source_timezone)

    def action_test_connection(self):
        self.ensure_one()
        self.check_access('write')
        if self.sync_mode == 'adms':
            return {'type': 'ir.actions.client', 'tag': 'display_notification',
                    'params': {'title': 'ADMS Push', 'message': 'ADMS endpoint /iclock/cdata is ready', 'type': 'success'}}
        try:
            if self.sync_mode == 'direct':
                self._client().test_connection()
            else:
                self._client().authenticate()
        except BioTimeError as exc:
            raise UserError('BioTime connection failed: %s' % exc) from exc
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': 'BioTime', 'message': 'Connection successful', 'type': 'success'}}

    @api.model
    def _cron_sync(self):
        for config in self.sudo().search([]):
            config.action_sync()

    def action_sync(self):
        self.ensure_one()
        self.check_access('write')
        if self.sync_mode == 'adms':
            return True
        self.env.cr.execute('SELECT pg_try_advisory_xact_lock(94731, %s)', [self.id])
        if not self.env.cr.fetchone()[0]:
            raise UserError('A sync is already running.')
        now = fields.Datetime.now()
        since = (self.last_sync_at or now) - timedelta(hours=self.lookback_hours)
        tz = ZoneInfo(self.source_timezone)

        def local(dt):
            return dt.replace(tzinfo=timezone.utc).astimezone(tz).strftime('%Y-%m-%d %H:%M:%S')

        client = self._client()
        notes = []
        failed = False
        try:
            if self.sync_mode == 'direct':
                rows = list(client.transactions(since=since))
            else:
                rows = list(client.transactions(local(since), local(now), self._token(client)))
        except BioTimeError:
            if self.sync_mode == 'api':
                self._reset_token()
            failed = True
            rows = []
            notes.append('API request failed. Check connection and credentials.')
        return self.ingest_rows(rows, now=now, failed=failed, extra_notes=notes)

    def ingest_rows(self, rows, now=None, failed=False, extra_notes=None):
        self.ensure_one()
        now = now or fields.Datetime.now()
        fetched = len(rows)
        paired = 0
        notes = list(extra_notes or [])
        errors = 1 if failed else 0
        punches = self.env['biotime.punch'].sudo()
        company = self.company_id.id
        pending = punches
        for row in rows:
            try:
                with self.env.cr.savepoint():
                    if not isinstance(row, dict) or row.get('id') in (None, ''):
                        raise ValueError()
                    tx = str(row['id'])
                    code = str(row.get('emp_code') or '').strip()
                    terminal = str(row.get('terminal_sn') or '<unknown>')
                    punch = punches.search([('company_id', '=', company), ('tx_id', '=', tx),
                                            ('terminal_sn', '=', terminal)], limit=1)
                    if punch and punch.state in ('paired', 'ignored'):
                        continue
                    employee = self.env['hr.employee'].sudo().search([
                        ('company_id', '=', company), '|', ('biotime_emp_code', '=', code),
                        '&', ('biotime_emp_code', '=', False), ('barcode', '=', code)], limit=2)
                    if not code or len(employee) != 1:
                        errors += 1
                        notes.append(f'Transaction {tx}: employee missing or ambiguous')
                        continue
                    if not punch:
                        state = row.get('punch_state')
                        punch = punches.create(dict(
                            company_id=company, tx_id=tx, terminal_sn=terminal, emp_code=code,
                            employee_id=employee.id, punch_time=to_utc(row['punch_time'], self.source_timezone),
                            punch_state='' if state is None else str(state)))
                    pending |= punch
            except (ValueError, TypeError, AttributeError, KeyError, UserError, InvalidTimeError):
                errors += 1
                notes.append('Invalid transaction or timestamp.')
        for punch in pending.sorted(lambda p: (p.employee_id.id, p.punch_time, p.id)):
            try:
                with self.env.cr.savepoint():
                    punch.error_message = False
                    paired += int(self._pair(punch))
                    if punch.state == 'unpaired':
                        errors += 1
                        notes.append(f'Transaction {punch.tx_id}: unpaired or outside shift limits')
            except UserError:
                punch.write({'state': 'error', 'error_message': 'Attendance validation failed.'})
                errors += 1
                notes.append(f'Transaction {punch.tx_id}: attendance validation failed')
        self.env['biotime.sync.log'].sudo().create(dict(
            company_id=company, status='failed' if failed else 'partial' if errors else 'success',
            fetched=fetched, paired=paired, errors=errors, details='\n'.join(notes)[:20000]))
        if not failed:
            self.last_sync_at = now
        return True

    def _pair(self, punch):
        attendance = self.env['hr.attendance'].sudo()
        open_att = attendance.search([('employee_id', '=', punch.employee_id.id),
                                      ('check_out', '=', False)], order='check_in desc', limit=1)
        # 0 and 1 are provisional pending a live-server sample. Other states stay unpaired.
        state = punch.punch_state
        if state and state not in ('0', '1'):
            punch.state = 'unpaired'
            return False
        kind = ('in' if state == '0' else 'out' if state == '1'
                else 'out' if open_att else 'in')
        previous = self.env['biotime.punch'].sudo().search([
            ('employee_id', '=', punch.employee_id.id), ('id', '!=', punch.id),
            ('punch_time', '<=', punch.punch_time), ('state', '=', 'paired')],
            order='punch_time desc', limit=1)
        if previous and punch.punch_time - previous.punch_time < timedelta(minutes=self.debounce_minutes):
            punch.state = 'ignored'
            return False
        if kind == 'in':
            if open_att:
                punch.state = 'unpaired'
                return False
            attendance.create({'employee_id': punch.employee_id.id, 'check_in': punch.punch_time,
                               'checkin_punch_id': punch.id})
        else:
            if not open_att or punch.punch_time <= open_att.check_in or (punch.punch_time - open_att.check_in) > timedelta(hours=self.max_shift_hours):
                punch.state = 'unpaired'
                return False
            open_att.write({'check_out': punch.punch_time, 'checkout_punch_id': punch.id})
        punch.state = 'paired'
        return True
