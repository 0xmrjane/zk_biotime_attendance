{
    'name': 'ZKBioTime Attendance Sync',
    'version': '18.0.1.0.1',
    'author': 'Mrjane888',
    'category': 'Human Resources/Attendances',
    'license': 'LGPL-3',
    'depends': ['hr_attendance'],
    'external_dependencies': {'python': ['requests', 'pytz']},
    'data': ['security/ir.model.access.csv', 'security/rules.xml', 'views/biotime_views.xml', 'data/ir_cron_data.xml'],
    'installable': True,
    'application': True,
}
