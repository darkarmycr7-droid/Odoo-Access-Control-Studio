from odoo import models
from odoo.http import request
from odoo.tools.misc import hmac


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _handle_debug(cls):
        super()._handle_debug()
        if request.session.debug and request.session.uid:
            # some routes (the web client page itself) run without a user: use the session's
            env = request.env(user=request.session.uid, su=False)
            rules = env['acs.profile']._acs_rules()
            if rules and rules['block_debug']:
                request.session.debug = ''

    def session_info(self):
        info = super().session_info()
        self._acs_session_info(info)
        return info

    def _acs_session_info(self, info):
        version = self.env['ir.config_parameter'].sudo().get_int('access_control_studio.version')
        if version and info.get('registry_hash'):
            # views and menus are cached in the browser per registry hash: a new hash after a
            # rule change makes every browser load them again
            info['registry_hash'] = hmac(self.env(su=True), 'webclient-cache',
                                         f"{info['registry_hash']}-acs-{version}")
        info['acs_rules'] = self.env['acs.profile']._acs_client_rules()
