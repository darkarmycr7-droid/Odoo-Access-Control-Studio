from lxml import etree

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools.safe_eval import safe_eval

ELEMENT_KINDS = [
    ('button', 'Buttons'),
    ('smart', 'Smart Buttons'),
    ('page', 'Tabs'),
    ('link', 'Links'),
    ('filter', 'Search Filters'),
    ('groupby', 'Group By'),
]
SCANNED_VIEW_TYPES = ('form', 'list', 'kanban', 'search')


class AcsRuleMixin(models.AbstractModel):
    """Common part of the per-model rule lines."""
    _name = 'acs.rule.mixin'
    _description = 'Access Control Studio: Rule Line'

    profile_id = fields.Many2one('acs.profile', required=True, ondelete='cascade', index=True)
    model_id = fields.Many2one(
        'ir.model', string="Model", required=True, ondelete='cascade',
        domain=[('transient', '=', False)])
    model = fields.Char(related='model_id.model', store=True, string="Technical Name")
    note = fields.Char("Note")

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self.env['acs.profile']._acs_changed()
        return records

    def write(self, vals):
        res = super().write(vals)
        self.env['acs.profile']._acs_changed()
        return res

    def unlink(self):
        res = super().unlink()
        self.env['acs.profile']._acs_changed()
        return res


class AcsModelRule(models.Model):
    _name = 'acs.model.rule'
    _inherit = ['acs.rule.mixin']
    _description = 'Access Control Studio: Model Rule'
    _order = 'model, id'

    readonly = fields.Boolean("Read-Only", help="No create, edit or delete on this model.")
    no_create = fields.Boolean("No Create")
    no_edit = fields.Boolean("No Edit")
    no_delete = fields.Boolean("No Delete")
    no_archive = fields.Boolean("No Archive", help="Archive and Unarchive are refused, whatever the route.")
    no_duplicate = fields.Boolean("No Duplicate")
    no_export = fields.Boolean("No Export")
    no_import = fields.Boolean("No Import")
    view_type_ids = fields.Many2many(
        'acs.view.type', 'acs_model_rule_view_type_rel', 'rule_id', 'view_type_id', string="Hidden Views",
        help="These view types are removed from the menus and actions of this model. The first "
             "remaining view opens instead; at least one view always stays.")
    hidden_server_action_ids = fields.Many2many(
        'ir.actions.server', 'acs_model_rule_server_action_rel', 'rule_id', 'action_id',
        string="Hidden Actions", help="Server actions removed from the Action menu of this model.")
    hidden_window_action_ids = fields.Many2many(
        'ir.actions.act_window', 'acs_model_rule_window_action_rel', 'rule_id', 'action_id',
        string="Hidden Wizards", help="Wizards and windows removed from the Action menu of this model.")
    hidden_report_ids = fields.Many2many(
        'ir.actions.report', 'acs_model_rule_report_rel', 'rule_id', 'report_id',
        string="Hidden Reports", help="Reports removed from the Print menu of this model.")
    hide_chatter = fields.Boolean("Hide Chatter")
    hide_send = fields.Boolean("Hide Send Message")
    hide_note = fields.Boolean("Hide Log Note")
    hide_activity = fields.Boolean("Hide Activities")
    summary = fields.Char(compute='_compute_summary')

    @api.depends('readonly', 'no_create', 'no_edit', 'no_delete', 'no_archive', 'no_duplicate',
                 'no_export', 'no_import', 'view_type_ids', 'hidden_server_action_ids',
                 'hidden_window_action_ids', 'hidden_report_ids', 'hide_chatter',
                 'hide_send', 'hide_note', 'hide_activity')
    def _compute_summary(self):
        labels = self._fields
        for rule in self:
            parts = [labels[name].string for name in (
                'readonly', 'no_create', 'no_edit', 'no_delete', 'no_archive', 'no_duplicate',
                'no_export', 'no_import', 'hide_chatter', 'hide_send', 'hide_note', 'hide_activity')
                if rule[name]]
            if rule.view_type_ids:
                parts.append(self.env._("Views hidden: %s", ", ".join(rule.view_type_ids.mapped('name'))))
            hidden = len(rule._hidden_actions())
            if hidden:
                parts.append(self.env._("%s actions/reports hidden", hidden))
            rule.summary = " · ".join(parts)

    def _hidden_actions(self):
        """All hidden actions of the rule, as ir.actions.actions records."""
        ids = (self.hidden_server_action_ids.ids + self.hidden_window_action_ids.ids + self.hidden_report_ids.ids)
        return self.env['ir.actions.actions'].sudo().browse(ids)

    @api.onchange('model_id')
    def _onchange_model_id(self):
        self.hidden_server_action_ids = self.hidden_window_action_ids = self.hidden_report_ids = False

    @api.constrains('hidden_server_action_ids', 'hidden_window_action_ids', 'hidden_report_ids', 'model_id')
    def _check_actions(self):
        for rule in self:
            wrong = rule._hidden_actions().filtered(lambda a: a.binding_model_id != rule.model_id)
            if wrong:
                raise ValidationError(self.env._(
                    "These actions are not in the Action or Print menu of %(model)s: %(actions)s",
                    model=rule.model_id.name, actions=", ".join(wrong.mapped('name'))))


class AcsFieldRule(models.Model):
    _name = 'acs.field.rule'
    _inherit = ['acs.rule.mixin']
    _description = 'Access Control Studio: Field Rule'
    _order = 'model, id'

    field_ids = fields.Many2many(
        'ir.model.fields', 'acs_field_rule_field_rel', 'rule_id', 'field_id', string="Fields",
        required=True, domain="[('model_id', '=', model_id)]")
    invisible = fields.Boolean("Invisible", help="Hidden on screens (lists, forms, search).")
    readonly = fields.Boolean("Read-Only", help="Shown but not editable. Changes sent from a form or an import are refused.")
    required = fields.Boolean("Required", help="Must be filled in on forms.")
    no_open = fields.Boolean("No Open Link", help="Relational fields show their value without the link to open the record.")

    @api.onchange('model_id')
    def _onchange_model_id(self):
        self.field_ids = False

    @api.constrains('invisible', 'readonly', 'required', 'no_open')
    def _check_something(self):
        for rule in self:
            if not (rule.invisible or rule.readonly or rule.required or rule.no_open):
                raise ValidationError(self.env._("Choose at least one option for the fields of %s.", rule.model_id.name))
            if rule.invisible and rule.required:
                raise ValidationError(self.env._("A field cannot be both invisible and required."))

    @api.constrains('field_ids', 'model_id')
    def _check_fields(self):
        for rule in self:
            if rule.field_ids.filtered(lambda f: f.model_id != rule.model_id):
                raise ValidationError(self.env._("All fields must belong to %s.", rule.model_id.name))


class AcsRecordRule(models.Model):
    _name = 'acs.record.rule'
    _inherit = ['acs.rule.mixin']
    _description = 'Access Control Studio: Record Filter'
    _order = 'model, id'

    domain = fields.Char(
        "Records Allowed", default="[]", required=True,
        help="Only records matching this filter can be used for the operations ticked below. "
             "You can use 'user' (the current user), 'company_ids' and 'company_id'.")
    apply_read = fields.Boolean("Read", default=True)
    apply_write = fields.Boolean("Edit", default=True)
    apply_create = fields.Boolean("Create", default=True)
    apply_unlink = fields.Boolean("Delete", default=True)

    @api.constrains('domain', 'model')
    def _check_domain(self):
        for rule in self:
            if not (rule.apply_read or rule.apply_write or rule.apply_create or rule.apply_unlink):
                raise ValidationError(self.env._("Tick at least one operation for the filter on %s.", rule.model_id.name))
            try:
                eval_context = self.env['ir.access']._eval_context()
                domain = Domain(safe_eval(rule.domain or '[]', eval_context))
                self.env[rule.model].sudo().search(domain, limit=1)
            except Exception as error:  # noqa: BLE001 -- shown to the user
                raise ValidationError(self.env._(
                    "The filter on %(model)s is not valid: %(error)s", model=rule.model_id.name, error=error))


class AcsElementRule(models.Model):
    _name = 'acs.element.rule'
    _inherit = ['acs.rule.mixin']
    _description = 'Access Control Studio: Hidden Screen Elements'
    _order = 'model, id'

    element_keys = fields.Json(
        "Hidden Elements", default=list,
        help="Buttons, smart buttons, tabs, links, filters and group-bys to hide, read from the model's views.")
    element_count = fields.Integer(compute='_compute_element_summary', string="Hidden")
    element_summary = fields.Char(compute='_compute_element_summary', string="Elements")

    @api.depends('element_keys', 'model')
    def _compute_element_summary(self):
        for rule in self:
            keys = rule.element_keys or []
            rule.element_count = len(keys)
            labels = {}
            if keys and rule.model and rule.model in self.env:
                labels = {e['key']: e['label'] for e in self.get_view_elements(rule.model)}
            rule.element_summary = ", ".join(labels.get(key, key.split(':', 1)[-1]) for key in keys[:6]) + (
                "…" if len(keys) > 6 else "")

    @api.onchange('model_id')
    def _onchange_model_id(self):
        self.element_keys = []

    @api.model
    def get_view_elements(self, model):
        """Every button, smart button, tab, link, filter and group-by found in the model's views.

        Returns a list of dicts ``{key, kind, label, name, views}`` sorted by kind and label.
        """
        if model not in self.env or self.env[model]._transient:
            raise UserError(self.env._("Unknown model %s.", model))
        Model = self.env[model].sudo()
        views = self.env['ir.ui.view'].sudo().search(
            [('model', '=', model), ('mode', '=', 'primary'), ('type', 'in', SCANNED_VIEW_TYPES)])
        found = {}
        to_scan = [(view.id, view.type, view.name) for view in views]
        # default views generated by Odoo when a model has none
        for view_type in SCANNED_VIEW_TYPES:
            if not views.filtered(lambda v, t=view_type: v.type == t):
                to_scan.append((None, view_type, view_type))
        for view_id, view_type, view_name in to_scan:
            try:
                arch = Model.get_view(view_id, view_type)['arch']
            except Exception:  # noqa: BLE001 -- a broken third-party view must not block the picker
                continue
            for kind, name, label in iter_view_elements(etree.fromstring(arch), view_type):
                key = f"{kind}:{name}"
                entry = found.setdefault(key, {'key': key, 'kind': kind, 'name': name, 'label': label, 'views': []})
                if view_name not in entry['views']:
                    entry['views'].append(view_name)
                if not entry['label'] and label:
                    entry['label'] = label
        order = {kind: index for index, (kind, _label) in enumerate(ELEMENT_KINDS)}
        for entry in found.values():
            entry['label'] = entry['label'] or entry['name']
            entry['views'] = ", ".join(entry['views'][:3]) + ("…" if len(entry['views']) > 3 else "")
        return sorted(found.values(), key=lambda e: (order[e['kind']], e['label'].lower(), e['name']))


def _text(node):
    return " ".join("".join(node.itertext()).split())


def _is_groupby(node):
    context = node.get('context') or ''
    return 'group_by' in context


def element_key(node, view_type):
    """``(kind, name)`` of a hideable element, or None."""
    tag = node.tag
    if tag == 'button':
        name = node.get('name')
        if not name:
            return None
        parent = node.getparent()
        while parent is not None:
            if parent.get('name') == 'button_box' or 'oe_button_box' in (parent.get('class') or ''):
                return ('smart', name)
            parent = parent.getparent()
        return ('button', name)
    if tag == 'page' and view_type == 'form':
        name = node.get('name') or node.get('string')
        return ('page', name) if name else None
    if tag == 'a' and node.get('name') and node.get('type'):
        return ('link', node.get('name'))
    if tag == 'filter' and view_type == 'search' and node.get('name'):
        return ('groupby' if _is_groupby(node) else 'filter', node.get('name'))
    return None


def _walk(node):
    """Element nodes of a view, without descending into the sub-views of relational fields."""
    for child in node:
        if not isinstance(child.tag, str):
            continue
        yield child
        if child.tag != 'field':
            yield from _walk(child)


def iter_view_elements(root, view_type):
    for node in _walk(root):
        if node.tag not in ('button', 'page', 'a', 'filter'):
            continue
        key = element_key(node, view_type)
        if not key:
            continue
        kind, name = key
        label = node.get('string') or node.get('title') or _text(node)
        if not label:
            # smart buttons: the label sits on an inner statinfo field or span
            for inner in node.iter():
                if inner is not node and isinstance(inner.tag, str) and inner.get('string'):
                    label = inner.get('string')
                    break
        if not label:
            label = node.get('help') or _humanize(name)
        yield kind, name, (label or '')[:80]


def _humanize(name):
    words = name.replace('action_view_', '').replace('action_', '').replace('_', ' ').strip()
    return words[:1].upper() + words[1:] if words and not words.isdigit() else name
