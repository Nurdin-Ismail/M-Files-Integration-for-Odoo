{
    'name': 'M-Files Integration',
    'version': '1.0',
    'category': 'Document Management',
    'summary': 'Integrate Odoo with M-Files document management system',
    'depends': ['base', 'web'],
    'data': [
        'security/ir.model.access.csv',
        'views/mfiles_config_views.xml',
        'views/mfiles_upload_wizard_views.xml',
        'views/menu_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'mfiles_integration/static/src/js/mfiles_binary_field.js',
            'mfiles_integration/static/src/xml/mfiles_binary_field.xml',
        ],
    },
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}