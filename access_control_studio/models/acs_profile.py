import logging

from odoo import api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

CHATTER_PARTS = ('chatter', 'send', 'note', 'activity')


class AcsViewType(models.Model):
    _name = 'acs.view.type'
    _description = 'Access Control Studio: View Type'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    sequence = fields.Integer(default=10)

    _code_unique = models.Constraint('UNIQUE(code)', 'Each view type exists once.')


class AcsProfile(models.Model):
    _name = 'acs.profile'
    _description = 'Access Profile'
    _inherit = ['mail.thread']
    _order = 'sequence, name, id'

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    sequence = fields.Integer(default=10)
    color = fields.Integer()
    description = fields.Text(help="What this profile is for. Shown on the profile card.")

    # --- who ---------------------------------------------------------------
    user_ids = fields.Many2many(
        'res.users', 'acs_profile_user_rel', 'profile_id', 'user_id', string="Users",
        domain=[('share', '=', False)], tracking=True,
        help="Internal users this profile applies to.")
    group_ids = fields.Many2many(
        'res.groups', 'acs_profile_group_rel', 'profile_id', 'group_id', string="Groups",
        tracking=True,
        help="The profile also applies to every internal user who belongs to one of these groups "
             "(directly or through an implied group).")
    company_ids = fields.Many2many(
        'res.company', 'acs_profile_company_rel', 'profile_id', 'company_id', string="Companies",
        tracking=True,
        help="Leave empty to apply in every company. Otherwise the profile applies only while one "
             "of these companies is active in the company switcher.")
    affected_user_ids = fields.Many2many(
        'res.users', string="Affected Users", compute='_compute_affected_user_ids',
        help="Everyone this profile applies to, through users and groups. Access Control Studio "
             "administrators are never restricted and are not listed.")
    affected_user_count = fields.Integer(compute='_compute_affected_user_ids', string="Users Affected")

    # --- user level --------------------------------------------------------
    readonly_user = fields.Boolean(
        "Read-Only User", tracking=True,
        help="The users can open and read everything they normally can, but cannot create, edit "
             "or delete business records. Personal settings, discussions and wizards keep working.")
    block_login = fields.Boolean(
        "Block Login", tracking=True,
        help="The users cannot sign in. Open sessions end at their next request.")
    block_debug = fields.Boolean(
        "Block Developer Mode", tracking=True,
        help="Developer mode is switched off for these users, even with ?debug=1 in the address.")

    # --- everywhere --------------------------------------------------------
    hide_export = fields.Boolean("No Export Anywhere", tracking=True)
    hide_import = fields.Boolean("No Import Anywhere", tracking=True)
    hide_archive = fields.Boolean("No Archive Anywhere", tracking=True)
    hide_duplicate = fields.Boolean("No Duplicate Anywhere", tracking=True)
    hide_properties = fields.Boolean(
        "No Property Editing", tracking=True,
        help="Hides 'Add Properties' on forms, so users cannot add custom property fields.")
    hide_chatter = fields.Boolean("Hide Chatter Everywhere", tracking=True)
    hide_send = fields.Boolean("Hide Send Message Everywhere", tracking=True)
    hide_note = fields.Boolean("Hide Log Note Everywhere", tracking=True)
    hide_activity = fields.Boolean("Hide Activities Everywhere", tracking=True)

    # --- menus and per-model rules ----------------------------------------
    hide_menu_ids = fields.Many2many(
        'ir.ui.menu', 'acs_profile_menu_rel', 'profile_id', 'menu_id', string="Hidden Menus",
        help="These menus and everything under them are hidden.")
    model_rule_ids = fields.One2many('acs.model.rule', 'profile_id', string="Model Rules", copy=True)
    field_rule_ids = fields.One2many('acs.field.rule', 'profile_id', string="Field Rules", copy=True)
    record_rule_ids = fields.One2many('acs.record.rule', 'profile_id', string="Record Filters", copy=True)
    element_rule_ids = fields.One2many('acs.element.rule', 'profile_id', string="Screen Elements", copy=True)

    # --- counters for the cards --------------------------------------------
    menu_count = fields.Integer(compute='_compute_counts')
    model_rule_count = fields.Integer(compute='_compute_counts')
    field_rule_count = fields.Integer(compute='_compute_counts')
    record_rule_count = fields.Integer(compute='_compute_counts')
    element_rule_count = fields.Integer(compute='_compute_counts')
    switch_count = fields.Integer(compute='_compute_counts', string="Switches On")

    SWITCHES = ('readonly_user', 'block_login', 'block_debug', 'hide_export', 'hide_import',
                'hide_archive', 'hide_duplicate', 'hide_properties', 'hide_chatter', 'hide_send',
                'hide_note', 'hide_activity')

    @api.depends('user_ids', 'group_ids', 'group_ids.all_user_ids')
    def _compute_affected_user_ids(self):
        admin_group = self.env.ref('access_control_studio.group_acs_admin', raise_if_not_found=False)
        for profile in self:
            users = profile.user_ids | profile.group_ids.all_user_ids
            users = users.filtered(lambda u: not u.share and u.active)
            if admin_group:
                users = users.filtered(lambda u: admin_group not in u.all_group_ids)
            profile.affected_user_ids = users
            profile.affected_user_count = len(users)

    def _compute_counts(self):
        for profile in self:
            profile.menu_count = len(profile.hide_menu_ids)
            profile.model_rule_count = len(profile.model_rule_ids)
            profile.field_rule_count = len(profile.field_rule_ids)
            profile.record_rule_count = len(profile.record_rule_ids)
            profile.element_rule_count = len(profile.element_rule_ids)
            profile.switch_count = sum(bool(profile[name]) for name in self.SWITCHES)

    @api.constrains('hide_menu_ids')
    def _check_own_menu(self):
        root = self.env.ref('access_control_studio.menu_acs_root', raise_if_not_found=False)
        if not root:
            return
        for profile in self:
            if root in profile.hide_menu_ids:
                raise ValidationError(self.env._(
                    "The Access Control Studio menu cannot be hidden: its administrators are never "
                    "restricted, and other users do not see it anyway."))

    # ------------------------------------------------------------------
    # Cache maintenance
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self._acs_changed()
        records.filtered('block_login').affected_user_ids._acs_end_sessions()
        return records

    def write(self, vals):
        res = super().write(vals)
        self._acs_changed()
        if vals.get('block_login') or 'user_ids' in vals or 'group_ids' in vals or vals.get('active'):
            self.filtered('block_login').affected_user_ids._acs_end_sessions()
        return res

    def unlink(self):
        res = super().unlink()
        self._acs_changed()
        return res

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        for profile, vals in zip(self, vals_list):
            vals['name'] = self.env._("%s (copy)", profile.name)
            vals['active'] = False
        return vals_list

    @api.model
    def _acs_changed(self):
        """Rules changed: drop compiled rules in every worker, and make browsers reload views and menus."""
        self.env.transaction.invalidate_ormcache()
        param = self.env['ir.config_parameter'].sudo()
        param.set_int('access_control_studio.version', param.get_int('access_control_studio.version') + 1)

    # ------------------------------------------------------------------
    # Compiled rules
    # ------------------------------------------------------------------
    @api.model
    def _acs_admin_group_id(self):
        return self.env['ir.model.data']._xmlid_to_res_id(
            'access_control_studio.group_acs_admin', raise_if_not_found=False)

    @api.model
    def _acs_rules(self, user=None, company_ids=None):
        """The compiled rules for ``user`` (default: the current user), or None when nothing applies.

        Never restricted: superuser mode, the superuser, portal/public users and Access Control
        Studio administrators.
        """
        if user is None:
            if self.env.su:
                return None
            user = self.env.user
        if not user or user.id == api.SUPERUSER_ID or user.share:
            return None
        group_ids = frozenset(user._get_group_ids())
        if self._acs_admin_group_id() in group_ids:
            return None
        if company_ids is None:
            if user == self.env.user:
                company_ids = self.env.companies.ids
            else:
                company_ids = user.company_id.ids
        rules = self._acs_compile(user.id, group_ids, tuple(sorted(company_ids)))
        return rules or None

    @api.model
    @api.ormcache('uid', 'group_ids', 'company_ids')
    def _acs_compile(self, uid, group_ids, company_ids):
        """Merge every active profile that applies into one plain structure.

        Restrictions only add up: the result can never grant more than Odoo itself does.
        """
        profiles = self.sudo().with_context(active_test=True).search([])
        companies = set(company_ids)
        applied = profiles.filtered(
            lambda p: (uid in p.user_ids.ids or group_ids.intersection(p.group_ids.ids))
            and (not p.company_ids or companies.intersection(p.company_ids.ids)))
        if not applied:
            return {}
        rules = {
            'profile_ids': tuple(applied.ids),
            'readonly': any(applied.mapped('readonly_user')),
            'block_login': any(applied.mapped('block_login')),
            'block_debug': any(applied.mapped('block_debug')),
            'global': {
                'export': any(applied.mapped('hide_export')),
                'import': any(applied.mapped('hide_import')),
                'archive': any(applied.mapped('hide_archive')),
                'duplicate': any(applied.mapped('hide_duplicate')),
                'properties': any(applied.mapped('hide_properties')),
                'chatter': any(applied.mapped('hide_chatter')),
                'send': any(applied.mapped('hide_send')),
                'note': any(applied.mapped('hide_note')),
                'activity': any(applied.mapped('hide_activity')),
            },
            'menus': frozenset(),
            'models': {},
            'fields': {},
            'domains': {},
            'elements': {},
        }
        if applied.hide_menu_ids:
            menus = self.env['ir.ui.menu'].sudo().with_context(active_test=False).search(
                [('id', 'child_of', applied.hide_menu_ids.ids)])
            rules['menus'] = frozenset(menus.ids)

        def model_entry(model):
            return rules['models'].setdefault(model, {
                'deny': set(), 'archive': False, 'duplicate': False, 'export': False,
                'import': False, 'view_types': set(), 'actions': set(),
                'chatter': False, 'send': False, 'note': False, 'activity': False,
            })

        for rule in applied.model_rule_ids:
            entry = model_entry(rule.model)
            if rule.readonly:
                entry['deny'].update(('create', 'write', 'unlink'))
            for flag, operation in (('no_create', 'create'), ('no_edit', 'write'), ('no_delete', 'unlink')):
                if rule[flag]:
                    entry['deny'].add(operation)
            for flag, key in (('no_archive', 'archive'), ('no_duplicate', 'duplicate'),
                              ('no_export', 'export'), ('no_import', 'import'),
                              ('hide_chatter', 'chatter'), ('hide_send', 'send'),
                              ('hide_note', 'note'), ('hide_activity', 'activity')):
                if rule[flag]:
                    entry[key] = True
            entry['view_types'].update(rule.view_type_ids.mapped('code'))
            entry['actions'].update(rule._hidden_actions().ids)

        for rule in applied.field_rule_ids:
            model_fields = rules['fields'].setdefault(rule.model, {})
            for field in rule.field_ids:
                flags = model_fields.setdefault(field.name, set())
                for flag in ('invisible', 'readonly', 'required', 'no_open'):
                    if rule[flag]:
                        flags.add(flag)

        for rule in applied.record_rule_ids:
            operations = {op for flag, op in (('apply_read', 'read'), ('apply_write', 'write'),
                                              ('apply_create', 'create'), ('apply_unlink', 'unlink'))
                          if rule[flag]}
            if operations and rule.domain:
                rules['domains'].setdefault(rule.model, []).append((frozenset(operations), rule.domain))

        for rule in applied.element_rule_ids:
            rules['elements'].setdefault(rule.model, set()).update(rule.element_keys or [])

        rules['view_rules'] = bool(rules['fields'] or rules['elements'] or rules['models']
                                   or any(rules['global'].values()))
        return rules

    # ------------------------------------------------------------------
    # Web client
    # ------------------------------------------------------------------
    @api.model
    def _acs_client_rules(self):
        """The part of the rules the browser needs (action menu items and chatter buttons)."""
        rules = self._acs_rules()
        if not rules:
            return {}
        keys = ('export', 'import', 'archive', 'duplicate', 'chatter', 'send', 'note', 'activity')
        models_info = {}
        for model, entry in rules['models'].items():
            info = {key: True for key in keys if entry.get(key)}
            if 'unlink' in entry['deny']:
                info['delete'] = True
            if info:
                models_info[model] = info
        return {
            'global': {key: True for key, value in rules['global'].items() if value},
            'models': models_info,
        }

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------
    def action_view_affected_users(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Users affected by %s", self.name),
            'res_model': 'res.users',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.affected_user_ids.ids)],
            'context': {'create': False},
        }

    def action_effective_access(self):
        self.ensure_one()
        user = self.affected_user_ids[:1]
        return self.env['acs.effective.access'].action_open(user)
