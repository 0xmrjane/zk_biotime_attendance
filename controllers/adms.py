"""ADMS / iClock HTTP push receiver for multi-branch ZKTeco devices."""
from odoo import http
from odoo.http import request


def parse_adms_attlog(body, terminal_sn):
    """Parse tab-separated ZKTeco ATTLOG lines into transaction dicts."""
    rows = []
    for line in (body or '').splitlines():
        parts = [p.strip() for p in line.split('\t')]
        if len(parts) < 2 or not parts[0] or not parts[1]:
            continue
        emp_code = parts[0]
        punch_time = parts[1]
        punch_state = parts[2] if len(parts) > 2 else ''
        rows.append({
            'id': f'{emp_code}_{punch_time}',
            'terminal_sn': terminal_sn,
            'emp_code': emp_code,
            'punch_time': punch_time,
            'punch_state': punch_state,
        })
    return rows


class ZKTecoADMSController(http.Controller):
    @http.route(['/iclock/cdata', '/iclock/cdata.aspx'], type='http', auth='public', methods=['GET', 'POST'], csrf=False)
    def iclock_cdata(self, SN='', table='', **kwargs):
        if request.httprequest.method == 'GET':
            return request.make_response('OK', [('Content-Type', 'text/plain')])
        if table.upper() != 'ATTLOG':
            return request.make_response('OK', [('Content-Type', 'text/plain')])
        terminal_sn = (SN or '').strip() or '<unknown>'
        config = request.env['biotime.config'].sudo().search([('sync_mode', '=', 'adms')], limit=1)
        if not config:
            return request.make_response('OK', [('Content-Type', 'text/plain')])
        body = request.httprequest.get_data(as_text=True)
        rows = parse_adms_attlog(body, terminal_sn)
        if rows:
            config.ingest_rows(rows)
        return request.make_response(f'OK: {len(rows)}', [('Content-Type', 'text/plain')])

    @http.route(['/iclock/getrequest', '/iclock/getrequest.aspx'], type='http', auth='public', methods=['GET'], csrf=False)
    def iclock_getrequest(self, **kwargs):
        return request.make_response('OK', [('Content-Type', 'text/plain')])
