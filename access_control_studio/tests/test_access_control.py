from lxml import etree

from odoo import Command
from odoo.exceptions import AccessDenied, AccessError, ValidationError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class AcsCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env.company
        cls.company_b = cls.env['res.company'].create({'name': 'ACS Company B'})
        cls.user = new_test_user(
            cls.env, login='acs_user', password='acs_user_pw_123',
            groups='base.group_user,base.group_partner_manager',
            company_ids=[Command.set([cls.company_a.id, cls.company_b.id])],
        )
        cls.other = new_test_user(cls.env, login='acs_other', groups='base.group_user,base.group_partner_manager')
        cls.acs_admin = new_test_user(
            cls.env, login='acs_admin', groups='base.group_user,base.group_partner_manager,access_control_studio.group_acs_admin')
        cls.partner_visible = cls.env['res.partner'].create({'name': 'ACS Visible', 'email': 'v@example.com'})
        cls.partner_hidden = cls.env['res.partner'].create({'name': 'ACS Secret'})
        cls.Profile = cls.env['acs.profile']

    def profile(self, **vals):
        vals.setdefault('name', 'Test profile')
        vals.setdefault('user_ids', [Command.set(self.user.ids)])
        return self.Profile.create(vals)

    def model_id(self, model='res.partner'):
        return self.env['ir.model']._get_id(model)

    def as_user(self, user=None, companies=None):
        user = user or self.user
        env = self.env(user=user)
        if companies:
            env = env(context=dict(env.context, allowed_company_ids=companies.ids))
        return env

    def arch(self, view_type, user=None, model='res.partner'):
        result = self.as_user(user)[model].get_view(view_type=view_type)
        return etree.fromstring(result['arch'])


class TestEnforcement(AcsCase):

    def test_01_no_profile_means_standard_odoo(self):
        Partner = self.as_user()['res.partner']
        self.assertIsNone(self.Profile.with_user(self.user)._acs_rules())
        self.assertTrue(Partner.browse().has_access('create'))
        Partner.create({'name': 'Free to create'})

    def test_02_readonly_user(self):
        self.profile(readonly_user=True)
        Partner = self.as_user()['res.partner']
        self.assertTrue(Partner.search([('id', '=', self.partner_visible.id)]))
        with self.assertRaises(AccessError):
            Partner.create({'name': 'Nope'})
        with self.assertRaises(AccessError):
            Partner.browse(self.partner_visible.id).write({'name': 'Nope'})
        with self.assertRaises(AccessError):
            Partner.browse(self.partner_hidden.id).unlink()
        # personal settings keep working
        settings = self.as_user()['res.users.settings']._find_or_create_for_user(self.user)
        settings.write({'channel_notifications': 'no_notif'})
        # the form shows no create/edit/delete
        form = self.arch('form')
        self.assertEqual(form.get('create'), 'False')
        self.assertEqual(form.get('edit'), 'False')

    def test_03_model_operations(self):
        rule = self.profile(model_rule_ids=[Command.create({'model_id': self.model_id(), 'no_create': True})]).model_rule_ids
        Partner = self.as_user()['res.partner']
        with self.assertRaises(AccessError):
            Partner.create({'name': 'Nope'})
        Partner.browse(self.partner_visible.id).write({'name': 'Edit is fine'})
        rule.write({'no_create': False, 'no_edit': True})
        Partner.create({'name': 'Create is fine again'})
        with self.assertRaises(AccessError):
            Partner.browse(self.partner_visible.id).write({'name': 'Nope'})
        rule.write({'no_edit': False, 'no_delete': True})
        with self.assertRaises(AccessError):
            Partner.browse(self.partner_hidden.id).unlink()
        # another user is untouched
        self.as_user(self.other)['res.partner'].browse(self.partner_hidden.id).write({'name': 'Other may edit'})

    def test_04_record_filter(self):
        self.profile(record_rule_ids=[Command.create({
            'model_id': self.model_id(), 'domain': "[('name', 'ilike', 'ACS Visible')]",
            'apply_read': True, 'apply_write': True, 'apply_create': False, 'apply_unlink': False})])
        Partner = self.as_user()['res.partner']
        found = Partner.search([('name', 'ilike', 'ACS ')])
        self.assertIn(self.partner_visible, found)
        self.assertNotIn(self.partner_hidden, found)
        with self.assertRaises(AccessError):
            Partner.browse(self.partner_hidden.id).read(['name'])
        with self.assertRaises(AccessError):
            Partner.browse(self.partner_hidden.id).write({'name': 'Nope'})
        Partner.browse(self.partner_visible.id).write({'name': 'ACS Visible 2'})

    def test_05_filter_uses_user_context(self):
        mine = self.env['res.partner'].with_user(self.user).create({'name': 'Mine'})
        self.profile(record_rule_ids=[Command.create({
            'model_id': self.model_id(), 'domain': "[('create_uid', '=', user.id)]"})])
        found = self.as_user()['res.partner'].search([('id', 'in', (mine | self.partner_visible).ids)])
        self.assertEqual(found, mine)

    def test_06_group_targeting(self):
        group = self.env['res.groups'].create({'name': 'ACS test group'})
        self.Profile.create({'name': 'By group', 'group_ids': [Command.set(group.ids)], 'readonly_user': True})
        self.assertIsNone(self.Profile.with_user(self.user)._acs_rules())
        self.user.write({'group_ids': [Command.link(group.id)]})
        self.assertTrue(self.Profile.with_user(self.user)._acs_rules()['readonly'])
        self.user.write({'group_ids': [Command.unlink(group.id)]})
        self.assertIsNone(self.Profile.with_user(self.user)._acs_rules())

    def test_07_company_scope(self):
        self.profile(readonly_user=True, company_ids=[Command.set(self.company_b.ids)])
        env_a = self.as_user(companies=self.company_a)
        env_b = self.as_user(companies=self.company_b)
        env_a['res.partner'].create({'name': 'Allowed in A'})
        with self.assertRaises(AccessError):
            env_b['res.partner'].create({'name': 'Refused in B'})

    def test_08_administrators_are_never_restricted(self):
        self.Profile.create({'name': 'Everyone', 'user_ids': [Command.set(self.acs_admin.ids)], 'readonly_user': True,
                             'block_login': True})
        self.assertIsNone(self.Profile.with_user(self.acs_admin)._acs_rules())
        self.as_user(self.acs_admin)['res.partner'].create({'name': 'Admin creates'})
        profile = self.Profile.search([('name', '=', 'Everyone')])
        self.assertNotIn(self.acs_admin, profile.affected_user_ids)

    def test_09_restrictions_never_grant(self):
        portalish = new_test_user(self.env, login='acs_plain', groups='base.group_user')
        self.Profile.create({'name': 'Harmless', 'user_ids': [Command.set(portalish.ids)], 'hide_export': True})
        self.assertFalse(self.as_user(portalish)['res.groups'].browse().has_access('create'))

    def test_10_archive_and_duplicate(self):
        self.profile(model_rule_ids=[Command.create({'model_id': self.model_id(), 'no_archive': True, 'no_duplicate': True})])
        partner = self.as_user()['res.partner'].browse(self.partner_visible.id)
        with self.assertRaises(AccessError):
            partner.action_archive()
        with self.assertRaises(AccessError):
            partner.write({'active': False})
        with self.assertRaises(AccessError):
            partner.copy()
        partner.write({'name': 'Plain edit still fine'})
        self.assertEqual(self.arch('form').get('duplicate'), '0')

    def test_11_archive_everywhere(self):
        self.profile(hide_archive=True)
        tag = self.env['res.partner.category'].create({'name': 'ACS tag'})
        with self.assertRaises(AccessError):
            tag.with_user(self.user).action_archive()

    def test_12_export_and_import(self):
        self.profile(model_rule_ids=[Command.create({'model_id': self.model_id(), 'no_export': True, 'no_import': True})])
        Partner = self.as_user()['res.partner']
        with self.assertRaises(AccessError):
            Partner.browse(self.partner_visible.id).export_data(['name'])
        with self.assertRaises(AccessError):
            Partner.load(['name'], [['Imported']])
        lst = self.arch('list')
        self.assertEqual(lst.get('import'), '0')
        self.assertEqual(lst.get('export_xlsx'), '0')
        self.assertEqual(self.Profile.with_user(self.user)._acs_client_rules()['models']['res.partner'],
                         {'export': True, 'import': True})

    def test_13_field_rules_on_screens(self):
        field = lambda name: self.env['ir.model.fields']._get('res.partner', name)
        self.profile(field_rule_ids=[
            Command.create({'model_id': self.model_id(), 'field_ids': [Command.set(field('email').ids)], 'invisible': True}),
            Command.create({'model_id': self.model_id(), 'field_ids': [Command.set(field('phone').ids)], 'readonly': True}),
            Command.create({'model_id': self.model_id(), 'field_ids': [Command.set(field('website').ids)], 'required': True}),
            Command.create({'model_id': self.model_id(), 'field_ids': [Command.set(field('parent_id').ids)], 'no_open': True}),
        ])
        form = self.arch('form')
        emails = form.xpath("//field[@name='email']")
        self.assertTrue(emails)
        self.assertTrue(all(node.get('invisible') == '1' for node in emails if node.getparent().tag != 'list'))
        self.assertTrue(all(node.get('readonly') == '1' for node in form.xpath("//field[@name='phone']")))
        self.assertTrue(all(node.get('required') == '1' for node in form.xpath("//field[@name='website']")))
        self.assertIn("'no_open': True", form.xpath("//field[@name='parent_id']")[0].get('options'))
        lst = self.arch('list')
        for node in lst.xpath("/list/field[@name='email']"):
            self.assertEqual(node.get('column_invisible'), '1')
        # nested sub-views of the same model follow the rules too
        for node in form.xpath("//field[@name='child_ids']//field[@name='email']"):
            self.assertEqual(node.get('invisible'), '1')

    def test_14_readonly_field_is_refused_on_the_server(self):
        phone = self.env['ir.model.fields']._get('res.partner', 'phone')
        self.profile(field_rule_ids=[Command.create({'model_id': self.model_id(), 'field_ids': [Command.set(phone.ids)], 'readonly': True})])
        partner = self.as_user()['res.partner'].browse(self.partner_visible.id)
        with self.assertRaises(AccessError):
            partner.web_save({'phone': '123'}, {})
        with self.assertRaises(AccessError):
            self.as_user()['res.partner'].load(['name', 'phone'], [['Imp', '123']])
        partner.web_save({'name': 'Other fields are fine'}, {})
        # business logic writing the field is not blocked
        partner.write({'phone': '+1 555 0100'})

    def test_15_buttons_tabs_filters_hidden(self):
        elements = self.env['acs.element.rule'].get_view_elements('res.partner')
        kinds = {e['kind'] for e in elements}
        self.assertTrue({'page', 'filter'} <= kinds, kinds)
        page = next(e for e in elements if e['kind'] == 'page')
        filt = next(e for e in elements if e['kind'] == 'filter')
        self.profile(element_rule_ids=[Command.create({'model_id': self.model_id(), 'element_keys': [page['key'], filt['key']]})])
        form = self.arch('form')
        pages = [n for n in form.iter('page') if (n.get('name') or n.get('string')) == page['name']]
        self.assertTrue(pages and all(n.get('invisible') == '1' for n in pages))
        search = self.arch('search')
        filters = search.xpath("//filter[@name='%s']" % filt['name'])
        self.assertTrue(filters and filters[0].get('invisible') == '1')
        # the other user sees them
        self.assertFalse(self.arch('form', user=self.other).xpath("//page[@invisible='1'][@name='%s']" % page['name']))

    def test_16_chatter(self):
        self.profile(model_rule_ids=[Command.create({'model_id': self.model_id(), 'hide_chatter': True})])
        self.assertFalse(self.arch('form').xpath('//chatter'))
        self.assertTrue(self.arch('form', user=self.other).xpath('//chatter'))
        with self.assertRaises(AccessError):
            self.as_user()['res.partner']._acs_check_chatter_post('mail.mt_note')

    def test_17_chatter_parts(self):
        self.profile(hide_note=True)
        Partner = self.as_user()['res.partner']
        with self.assertRaises(AccessError):
            Partner._acs_check_chatter_post('mail.mt_note')
        Partner._acs_check_chatter_post('mail.mt_comment')
        self.assertEqual(self.Profile.with_user(self.user)._acs_client_rules()['global'], {'note': True})

    def test_18_menus(self):
        Menu = self.env['ir.ui.menu']
        parent = Menu.create({'name': 'ACS parent'})
        child = Menu.create({'name': 'ACS child', 'parent_id': parent.id,
                             'action': f"ir.actions.act_window,{self.env.ref('base.action_partner_form').id}"})
        visible = Menu.with_user(self.user)._visible_menu_ids()
        self.assertIn(child.id, visible)
        self.profile(hide_menu_ids=[Command.set(parent.ids)])
        visible = Menu.with_user(self.user)._visible_menu_ids()
        self.assertNotIn(child.id, visible)
        self.assertNotIn(parent.id, visible)
        self.assertIn(child.id, Menu.with_user(self.other)._visible_menu_ids())

    def test_19_own_menu_cannot_be_hidden(self):
        with self.assertRaises(ValidationError):
            self.profile(hide_menu_ids=[Command.set(self.env.ref('access_control_studio.menu_acs_root').ids)])

    def test_20_hidden_actions_and_view_types(self):
        action = self.env['ir.actions.server'].create({
            'name': 'ACS bound action', 'model_id': self.model_id(), 'state': 'code', 'code': 'pass',
            'binding_model_id': self.model_id()})
        bindings = self.env['ir.actions.actions'].with_user(self.user).get_bindings('res.partner')
        self.assertIn(action.id, [a['id'] for a in bindings.get('action', [])])
        self.profile(model_rule_ids=[Command.create({
            'model_id': self.model_id(), 'hidden_server_action_ids': [Command.set(action.ids)],
            'view_type_ids': [Command.set(self.env.ref('access_control_studio.view_type_kanban').ids)]})])
        bindings = self.env['ir.actions.actions'].with_user(self.user).get_bindings('res.partner')
        self.assertNotIn(action.id, [a['id'] for a in bindings.get('action', [])])
        window = self.env.ref('base.action_partner_form').with_user(self.user)._get_action_dict()
        self.assertNotIn('kanban', [view_type for _id, view_type in window['views']])
        self.assertNotIn('kanban', window['view_mode'])

    def test_21_block_login(self):
        self.env.flush_all()
        # sign-in works, then is refused once the profile blocks it
        self.user.with_user(self.user)._check_credentials(
            {'login': 'acs_user', 'password': 'acs_user_pw_123', 'type': 'password'}, {'interactive': False})
        token_before = self.user._session_token_get_values()
        self.profile(block_login=True)
        self.env.flush_all()
        with self.assertRaises(AccessDenied):
            self.user.with_user(self.user)._check_credentials(
                {'login': 'acs_user', 'password': 'acs_user_pw_123', 'type': 'password'}, {'interactive': False})
        self.assertNotEqual(token_before, self.user._session_token_get_values(), "open sessions must end")

    def test_22_rule_change_applies_at_once(self):
        profile = self.profile()
        Partner = self.as_user()['res.partner']
        Partner.create({'name': 'Before'})
        profile.readonly_user = True
        with self.assertRaises(AccessError):
            Partner.create({'name': 'After'})
        profile.active = False
        Partner.create({'name': 'Profile archived'})

    def test_23_invalid_filter_is_refused(self):
        with self.assertRaises(ValidationError):
            self.profile(record_rule_ids=[Command.create({'model_id': self.model_id(), 'domain': "[('no_such_field', '=', 1)]"})])

    def test_24_effective_access(self):
        self.profile(name='Sales lock', readonly_user=True, hide_export=True,
                     model_rule_ids=[Command.create({'model_id': self.model_id(), 'no_delete': True})])
        wizard = self.env['acs.effective.access'].create({'user_id': self.user.id})
        self.assertIn('Sales lock', wizard.summary)
        self.assertIn('Read-only user', wizard.summary)
        self.assertIn('res.partner', wizard.summary)
        self.assertGreaterEqual(wizard.restriction_count, 3)
        admin_view = self.env['acs.effective.access'].create({'user_id': self.acs_admin.id})
        self.assertTrue(admin_view.is_exempt)

    def test_25_copy_is_inactive_template(self):
        profile = self.profile(readonly_user=True, model_rule_ids=[Command.create({'model_id': self.model_id(), 'no_delete': True})])
        copy = profile.copy()
        self.assertFalse(copy.active)
        self.assertEqual(len(copy.model_rule_ids), 1)
        self.assertTrue(self.Profile.with_user(self.user)._acs_rules()['readonly'])


@tagged('post_install', '-at_install')
class TestDebugBlock(HttpCase):

    def test_developer_mode_is_switched_off(self):
        user = new_test_user(self.env, login='acs_dbg', password='acs_dbg_pw_123', groups='base.group_user')
        free = new_test_user(self.env, login='acs_free', password='acs_free_pw_123', groups='base.group_user')
        self.env['acs.profile'].create({'name': 'No debug', 'user_ids': [Command.set(user.ids)], 'block_debug': True})
        self.authenticate('acs_dbg', 'acs_dbg_pw_123')
        page = self.url_open('/odoo?debug=1').text
        self.assertIn('debug: ""', page)
        self.authenticate('acs_free', 'acs_free_pw_123')
        page = self.url_open('/odoo?debug=1').text
        self.assertIn('debug: "1"', page)
