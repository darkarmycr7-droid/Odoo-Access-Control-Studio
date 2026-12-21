from odoo import models
from odoo.exceptions import AccessError


class MailThread(models.AbstractModel):
    _inherit = 'mail.thread'

    def _acs_check_chatter_post(self, subtype_xmlid):
        """Refuse a chatter post the user's profile hides (used by the chatter route)."""
        rules = self.env['acs.profile']._acs_rules()
        if not rules:
            return
        from .base import _flag
        part = 'note' if subtype_xmlid == 'mail.mt_note' else 'send'
        if _flag(rules, self._name, 'chatter') or _flag(rules, self._name, part):
            raise AccessError(self.env._(
                "You are not allowed to post messages here." if part == 'send'
                else "You are not allowed to log notes here."))
