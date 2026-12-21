from odoo import api, models


class IrActionsActions(models.Model):
    _inherit = 'ir.actions.actions'

    @api.model
    def get_bindings(self, model_name):
        result = super().get_bindings(model_name)
        rules = self.env['acs.profile']._acs_rules(user=self.env.user)  # also when loaded in sudo
        entry = rules and rules['models'].get(model_name)
        if not entry or not entry['actions']:
            return result
        hidden = entry['actions']
        filtered = {}
        for binding_type, actions in result.items():
            kept = [action for action in actions if action.get('id') not in hidden]
            if kept:
                filtered[binding_type] = kept
        return filtered


class IrActionsAct_Window(models.Model):
    _inherit = 'ir.actions.act_window'

    def _get_action_dict(self):
        result = super()._get_action_dict()
        rules = self.env['acs.profile']._acs_rules(user=self.env.user)  # also when loaded in sudo
        entry = rules and rules['models'].get(result.get('res_model'))
        if not entry or not entry['view_types']:
            return result
        hidden = entry['view_types']
        views = [view for view in result.get('views') or [] if view[1] not in hidden]
        if views:  # at least one view always stays
            result['views'] = views
            result['view_mode'] = ",".join(view_type for _view_id, view_type in views)
        return result
