from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.model
    def _visible_menu_ids(self, debug=False):
        visible = super()._visible_menu_ids(debug)
        rules = self.env['acs.profile']._acs_rules(user=self.env.user)  # also when loaded in sudo
        if rules and rules['menus']:
            return visible - rules['menus']
        return visible
