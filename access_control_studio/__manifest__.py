{
    'name': 'Access Control Studio',
    'summary': 'Hide menus, fields, buttons, tabs and views, make users read-only, '
               'and limit records and actions per user or group — enforced on the server',
    'description': """
Access Control Studio lets an administrator restrict what users see and do,
without code, using Access Profiles that apply to chosen users and/or to every
member of chosen groups, optionally per company.

* read-only users, block login, block developer mode;
* hide menus and sub-menus;
* per model: no create, edit, delete, archive, duplicate, export or import,
  hide view types and hide actions and reports;
* per field: invisible, read-only, required, no "open record" link;
* record filters (domains) for read, edit, create and delete;
* hide buttons, smart buttons, tabs, links, search filters and group-bys;
* hide the chatter or only Send Message / Log Note / Activities;
* Effective Access viewer: what applies to a user, and from which profile.
""",
    'version': '20.0.1.0.0',
    'category': 'Productivity/Access Control',
    'license': 'LGPL-3',
    'author': 'Shaheen Muzamil Abas',
    'maintainer': 'Shaheen Muzamil Abas',
    'support': 'darkarmycr7@gmail.com',
    'price': 0.0,
    'currency': 'USD',
    'depends': ['base', 'web', 'mail'],
    'data': [
        'security/groups.xml',
        'security/ir.access.csv',
        'data/view_types.xml',
        'views/profile_views.xml',
        'views/rule_views.xml',
        'views/res_users_views.xml',
        'wizard/effective_access_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'access_control_studio/static/src/**/*',
        ],
    },
    'images': ['static/description/banner.png'],
    'uninstall_hook': '_uninstall_hook',
    'installable': True,
    'application': True,
}
