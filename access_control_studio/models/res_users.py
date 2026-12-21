from odoo import api, fields, models
from odoo.exceptions import AccessDenied


class ResUsers(models.Model):
    _inherit = 'res.users'

    acs_profile_ids = fields.Many2many(
        'acs.profile', 'acs_profile_user_rel', 'user_id', 'profile_id', string="Access Profiles",
        help="Profiles chosen for this user directly. Profiles that reach the user through a "
             "group are shown in the Effective Access viewer.")
    acs_session_salt = fields.Integer(copy=False, groups='base.group_system')

    def _get_session_token_fields(self):
        return super()._get_session_token_fields() | {'acs_session_salt'}

    def _acs_end_sessions(self):
        """End the open sessions of these users (their session token changes)."""
        for user in self.sudo():
            user.acs_session_salt += 1

    def _check_credentials(self, credential, env):
        auth_info = super()._check_credentials(credential, env)
        rules = self.env['acs.profile'].sudo()._acs_rules(user=self)
        if rules and rules['block_login']:
            raise AccessDenied(self.env._("Sign-in is blocked for this account. Contact your administrator."))
        return auth_info

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        if any('acs_profile_ids' in vals for vals in vals_list):
            self.env['acs.profile']._acs_changed()
        return users

    def write(self, vals):
        res = super().write(vals)
        if 'acs_profile_ids' in vals:
            self.env['acs.profile']._acs_changed()
        return res

    def action_acs_effective_access(self):
        self.ensure_one()
        return self.env['acs.effective.access'].action_open(self)
