{
    'name': 'ZKBioTime Attendance Sync',
    'version': '18.0.1.0.2',
    'author': 'Mrjane888',
    'summary': 'Review and import ZKBioTime punches into Odoo Attendances',
    'description': '''
ZKBioTime Attendance Sync
==========================

Review and import attendance transactions from ZKBio Time TH 9.0.6.
Each imported attendance keeps a reference to its source punch.

Configure a connection under BioTime > Settings, map employee codes,
test the connection, and run a manual sync. Review the punch and sync logs
before enabling the scheduled action.

Live server field mappings require verification before production use.
''',
    'category': 'Human Resources/Attendances',
    'license': 'LGPL-3',
    'depends': ['hr_attendance'],
    'external_dependencies': {'python': ['requests', 'pytz']},
    'data': ['security/ir.model.access.csv', 'security/rules.xml', 'views/biotime_views.xml', 'data/ir_cron_data.xml'],
    'installable': True,
    'application': True,
}
