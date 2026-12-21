import ast
import logging

from lxml import etree

from odoo import api, models
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.tools.safe_eval import safe_eval

from .acs_rules import element_key

_logger = logging.getLogger(__name__)

# Models a read-only user still writes to while using Odoo normally: personal settings,
# discussions, sessions and attachments (an attachment on a record still needs write
# access to that record).
READONLY_EXEMPT_PREFIXES = (
    'res.users.settings', 'res.users.log', 'res.device', 'res.users.apikeys', 'bus.',
    'mail.', 'discuss.', 'ir.attachment', 'ir.filters', 'ir.profile', 'web_tour.',
    'auth_totp.', 'res.users.identitycheck', 'spreadsheet.',
)
SUBVIEW_TAGS = ('list', 'form', 'kanban', 'graph', 'pivot', 'calendar')


def _readonly_exempt(model):
    return model._transient or model._abstract or model._name.startswith(READONLY_EXEMPT_PREFIXES)


def denied_operation(rules, model, operation):
    """True when the compiled ``rules`` forbid ``operation`` on the whole ``model``."""
    if operation != 'read' and rules['readonly'] and not _readonly_exempt(model):
        return True
    entry = rules['models'].get(model._name)
    return bool(entry and operation in entry['deny'])


def _flag(rules, model_name, key):
    if rules['global'].get(key):
        return True
    entry = rules['models'].get(model_name)
    return bool(entry and entry.get(key))


def _set_options(node, **values):
    raw = node.get('options')
    try:
        options = ast.literal_eval(raw) if raw else {}
    except (ValueError, SyntaxError):
        return  # an expression we cannot rewrite safely: leave the field as it is
    if not isinstance(options, dict):
        return
    options.update(values)
    node.set('options', repr(options))


class Base(models.AbstractModel):
    _inherit = 'base'

    # ------------------------------------------------------------------
    # Server-side access: the same check Odoo uses for every read, search,
    # create, write and delete (web client, API, imports, other modules)
    # ------------------------------------------------------------------
    @api.model
    def _access_domain(self, operation):
        domain = super()._access_domain(operation)
        if self.env.su or domain.is_false():
            return domain
        rules = self.env['acs.profile']._acs_rules()
        if not rules:
            return domain
        if denied_operation(rules, self, operation):
            return Domain.FALSE
        extra = [filter_domain for operations, filter_domain in rules['domains'].get(self._name, ())
                 if operation in operations]
        if not extra:
            return domain
        eval_context = self.env['ir.access']._eval_context()
        return domain & Domain.AND(Domain(safe_eval(text, eval_context)) for text in extra)

    def write(self, vals):
        if not self.env.su and self._active_name and self._active_name in vals:
            rules = self.env['acs.profile']._acs_rules()
            if rules and _flag(rules, self._name, 'archive'):
                raise AccessError(self.env._(
                    "You are not allowed to archive or unarchive %s records.", self._description))
        return super().write(vals)

    def copy(self, default=None):
        if not self.env.su:
            rules = self.env['acs.profile']._acs_rules()
            if rules and _flag(rules, self._name, 'duplicate'):
                raise AccessError(self.env._("You are not allowed to duplicate %s records.", self._description))
        return super().copy(default)

    def export_data(self, fields_to_export):
        if not self.env.su:
            rules = self.env['acs.profile']._acs_rules()
            if rules and _flag(rules, self._name, 'export'):
                raise AccessError(self.env._("You are not allowed to export %s records.", self._description))
        return super().export_data(fields_to_export)

    @api.model
    def load(self, fields, data):
        if not self.env.su:
            rules = self.env['acs.profile']._acs_rules()
            if rules:
                if _flag(rules, self._name, 'import'):
                    raise AccessError(self.env._("You are not allowed to import %s records.", self._description))
                self._acs_check_readonly_fields(rules, [path.split('/')[0] for path in fields])
        return super().load(fields, data)

    def web_save(self, vals, specification, next_id=None):
        if not self.env.su and vals:
            rules = self.env['acs.profile']._acs_rules()
            if rules:
                self._acs_check_readonly_fields(rules, vals)
        return super().web_save(vals, specification, next_id=next_id)

    def _acs_check_readonly_fields(self, rules, field_names):
        model_fields = rules['fields'].get(self._name)
        if not model_fields:
            return
        locked = [name for name in field_names if 'readonly' in model_fields.get(name, ())]
        if locked:
            raise AccessError(self.env._(
                "You are not allowed to change these fields: %s",
                ", ".join(self._fields[name].get_description(self.env)['string'] for name in locked
                          if name in self._fields)))

    # ------------------------------------------------------------------
    # Screens
    # ------------------------------------------------------------------
    @api.model
    def get_view(self, view_id=None, view_type='form', **options):
        result = super().get_view(view_id, view_type, **options)
        rules = self.env['acs.profile']._acs_rules()
        if not rules or not rules['view_rules']:
            return result
        root = etree.fromstring(result['arch'])
        if self._acs_apply_view(root, view_type, rules):
            result['arch'] = etree.tostring(root, encoding='unicode')
        return result

    @api.model
    def _acs_apply_view(self, root, view_type, rules):
        """Apply the rules to a view architecture in place. Returns True when something changed."""
        changed = False
        model_name = self._name
        if view_type in ('list', 'kanban'):
            if _flag(rules, model_name, 'import'):
                root.set('import', '0')
                changed = True
            if _flag(rules, model_name, 'export'):
                root.set('export_xlsx', '0')
                changed = True
        if view_type in ('form', 'list', 'kanban') and _flag(rules, model_name, 'duplicate'):
            root.set('duplicate', '0')
            changed = True
        if view_type == 'form' and _flag(rules, model_name, 'chatter'):
            for chatter in root.xpath(".//chatter | .//div[hasclass('oe_chatter')]"):
                chatter.getparent().remove(chatter)
                changed = True
        field_rules = rules['fields'].get(model_name, {})
        hidden = rules['elements'].get(model_name, ())
        changed |= self._acs_walk(root, view_type, field_rules, hidden, rules)
        return changed

    @api.model
    def _acs_walk(self, node, view_type, field_rules, hidden, rules):
        changed = False
        in_list = view_type == 'list'
        for child in node:
            if not isinstance(child.tag, str):
                continue
            if child.tag == 'field':
                flags = field_rules.get(child.get('name'))
                if flags:
                    changed = True
                    if 'invisible' in flags:
                        child.set('column_invisible' if in_list else 'invisible', '1')
                        if in_list:
                            child.set('invisible', '1')
                    else:
                        if 'readonly' in flags:
                            child.set('readonly', '1')
                            child.attrib.pop('force_save', None)
                        if 'required' in flags and view_type == 'form':
                            child.set('required', '1')
                    if 'no_open' in flags:
                        _set_options(child, no_open=True)
                # sub-views of relational fields follow the rules of their own model
                field = self._fields.get(child.get('name'))
                if field and field.relational and field.comodel_name in self.env:
                    for sub in child:
                        if isinstance(sub.tag, str) and sub.tag in SUBVIEW_TAGS:
                            changed |= self.env[field.comodel_name]._acs_apply_view(sub, sub.tag, rules)
                continue
            if child.tag == 'label' and 'invisible' in field_rules.get(child.get('for'), ()):
                child.set('invisible', '1')
                changed = True
            key = element_key(child, view_type)
            if key and f"{key[0]}:{key[1]}" in hidden:
                child.set('invisible', '1')
                changed = True
            changed |= self._acs_walk(child, view_type, field_rules, hidden, rules)
        return changed
