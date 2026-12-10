"""Direct TCP/IP pull boundary for ZKTeco attendance devices via pyzk."""
from datetime import datetime

from .biotime_client import BioTimeError, to_utc

try:
    from zk import ZK
except ImportError:  # pragma: no cover - optional dependency
    ZK = None


class ZKDeviceClient:
    """Pull raw attendance logs directly from a ZKTeco device over TCP/IP."""

    def __init__(self, ip, port=4370, timeout=15, password=0, source_timezone='Asia/Bangkok', terminal_sn=None):
        self.ip = ip
        self.port = int(port or 4370)
        self.timeout = timeout
        self.password = int(password or 0)
        self.source_timezone = source_timezone
        self.terminal_sn = terminal_sn or f'{self.ip}:{self.port}'

    def _connect(self):
        if ZK is None:
            raise BioTimeError('Python package "pyzk" is not installed.')
        zk = ZK(self.ip, port=self.port, timeout=self.timeout, password=self.password, force_udp=False, ommit_ping=False)
        try:
            return zk.connect()
        except Exception as exc:
            raise BioTimeError('Direct device connection failed') from exc

    def test_connection(self):
        conn = self._connect()
        try:
            return conn.get_serialnumber() or self.terminal_sn
        finally:
            conn.disconnect()

    def transactions(self, since=None):
        conn = self._connect()
        try:
            sn = conn.get_serialnumber() or self.terminal_sn
            logs = conn.get_attendance() or []
            for att in logs:
                ts = att.timestamp
                if isinstance(ts, datetime):
                    ts_str = ts.strftime('%Y-%m-%d %H:%M:%S')
                else:
                    ts_str = str(ts)
                utc_dt = to_utc(ts_str, self.source_timezone)
                if since and utc_dt < since:
                    continue
                uid = getattr(att, 'uid', None) or f'{att.user_id}_{ts_str}'
                yield {
                    'id': str(uid),
                    'terminal_sn': str(sn),
                    'emp_code': str(att.user_id),
                    'punch_time': ts_str,
                    'punch_state': str(getattr(att, 'punch', '')),
                }
        except BioTimeError:
            raise
        except Exception as exc:
            raise BioTimeError('Failed to fetch device attendance') from exc
        finally:
            conn.disconnect()
