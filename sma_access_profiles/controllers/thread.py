from odoo.http import request

from odoo.addons.mail.controllers.thread import ThreadController
from odoo.addons.mail.tools.discuss import mail_route


class AcsThreadController(ThreadController):

    @mail_route("/mail/message/post", methods=["POST"], type="jsonrpc", auth="public")
    def mail_message_post(self, thread_model, thread_id, post_data, context=None, **kwargs):
        if (request.env.user and not request.env.user._is_public() and thread_model in request.env
                and thread_model != 'discuss.channel'
                and hasattr(request.env[thread_model], '_acs_check_chatter_post')):
            request.env[thread_model]._acs_check_chatter_post((post_data or {}).get('subtype_xmlid'))
        return super().mail_message_post(thread_model, thread_id, post_data, context=context, **kwargs)
