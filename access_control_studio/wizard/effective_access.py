from markupsafe import Markup, escape

from odoo import api, fields, models

OPERATION_LABELS = {'create': "create", 'write': "edit", 'unlink': "delete", 'read': "read"}


class AcsEffectiveAccess(models.TransientModel):
    _name = 'acs.effective.access'
    _description = 'Access Control Studio: Effective Access'

    user_id = fields.Many2one('res.users', string="User", domain=[('share', '=', False)])
    company_ids = fields.Many2many(
        'res.company', string="Active Companies",
        help="The companies the user has switched on. Profiles limited to other companies are left out.")
    summary = fields.Html(compute='_compute_summary', sanitize=False)
    is_exempt = fields.Boolean(compute='_compute_summary')
    restriction_count = fields.Integer(compute='_compute_summary')

    @api.model
    def action_open(self, user=None):
        vals = {}
        if user:
            vals = {'user_id': user.id, 'company_ids': [(6, 0, user.company_ids.ids)]}
        wizard = self.create(vals)
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Effective Access"),
            'res_model': self._name,
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    @api.onchange('user_id')
    def _onchange_user_id(self):
        self.company_ids = self.user_id.company_ids

    @api.depends('user_id', 'company_ids')
    def _compute_summary(self):
        Profile = self.env['acs.profile']
        for wizard in self:
            wizard.is_exempt = False
            wizard.restriction_count = 0
            user = wizard.user_id
            if not user:
                wizard.summary = Markup('<p class="text-muted">%s</p>') % self.env._("Choose a user.")
                continue
            if user.id == api.SUPERUSER_ID or Profile._acs_admin_group_id() in user._get_group_ids():
                wizard.is_exempt = True
                wizard.summary = Markup('<div class="alert alert-info mb-0">%s</div>') % self.env._(
                    "%s is an Access Control Studio administrator and is never restricted.", user.name)
                continue
            companies = wizard.company_ids or user.company_ids
            rules = Profile._acs_rules(user=user, company_ids=companies.ids)
            if not rules:
                wizard.summary = Markup('<div class="alert alert-success mb-0">%s</div>') % self.env._(
                    "No profile applies: %s has exactly the access Odoo gives them.", user.name)
                continue
            wizard.summary, wizard.restriction_count = self._render(user, rules)

    def _render(self, user, rules):
        _ = self.env._
        Model = self.env['ir.model'].sudo()
        group_ids = set(user._get_group_ids())
        out = []
        count = 0

        def section(title, rows):
            if rows:
                out.append(Markup('<h5 class="acs-ea-title">%s</h5><ul class="acs-ea-list">%s</ul>') % (
                    title, Markup().join(Markup('<li>%s</li>') % row for row in rows)))

        profiles = self.env['acs.profile'].sudo().browse(rules['profile_ids'])
        rows = []
        for profile in profiles:
            if user in profile.user_ids:
                source = _("chosen directly")
            else:
                groups = profile.group_ids.filtered(lambda g: g.id in group_ids)
                source = _("through %s", ", ".join(groups.mapped('display_name')))
            rows.append(Markup('<b>%s</b> <span class="text-muted">— %s</span>') % (profile.name, source))
        section(_("Profiles applied"), rows)

        switches = [(rules['readonly'], _("Read-only user: no create, edit or delete on business records")),
                    (rules['block_login'], _("Sign-in blocked")),
                    (rules['block_debug'], _("Developer mode blocked"))]
        labels = {'export': _("Export"), 'import': _("Import"), 'archive': _("Archive"),
                  'duplicate': _("Duplicate"), 'properties': _("Property editing"),
                  'chatter': _("Chatter"), 'send': _("Send Message"), 'note': _("Log Note"),
                  'activity': _("Activities")}
        rows = [text for on, text in switches if on]
        hidden_everywhere = [labels[key] for key, on in rules['global'].items() if on]
        if hidden_everywhere:
            rows.append(_("Hidden or refused everywhere: %s", ", ".join(hidden_everywhere)))
        count += len(rows)
        section(_("User"), rows)

        if rules['menus']:
            menus = self.env['ir.ui.menu'].sudo().browse(sorted(rules['menus']))
            top = menus.filtered(lambda m: m.parent_id not in menus)
            count += len(top)
            section(_("Hidden menus (with everything under them)"), top.mapped('complete_name'))

        def model_label(model):
            record = Model._get(model)
            return f"{record.name} ({model})" if record else model

        all_models = sorted(set(rules['models']) | set(rules['fields']) | set(rules['domains'])
                            | set(rules['elements']))
        for model in all_models:
            rows = []
            entry = rules['models'].get(model)
            if entry:
                if entry['deny']:
                    rows.append(_("Refused: %s", ", ".join(OPERATION_LABELS[op] for op in sorted(entry['deny']))))
                flags = [labels[key] for key in ('archive', 'duplicate', 'export', 'import', 'chatter',
                                                 'send', 'note', 'activity') if entry.get(key)]
                if flags:
                    rows.append(_("Hidden or refused: %s", ", ".join(flags)))
                if entry['view_types']:
                    names = dict(self.env['acs.view.type'].sudo().search([]).mapped(lambda v: (v.code, v.name)))
                    rows.append(_("Hidden views: %s", ", ".join(names.get(code, code) for code in sorted(entry['view_types']))))
                if entry['actions']:
                    actions = self.env['ir.actions.actions'].sudo().browse(sorted(entry['actions'])).exists()
                    rows.append(_("Hidden actions: %s", ", ".join(actions.mapped('name'))))
            fields_info = rules['fields'].get(model, {})
            if fields_info and model in self.env:
                by_flag = {}
                for fname, flags in fields_info.items():
                    for flag in flags:
                        field = self.env[model]._fields.get(fname)
                        by_flag.setdefault(flag, []).append(field.string if field else fname)
                names = {'invisible': _("Invisible"), 'readonly': _("Read-only"),
                         'required': _("Required"), 'no_open': _("No open link")}
                for flag in ('invisible', 'readonly', 'required', 'no_open'):
                    if flag in by_flag:
                        rows.append(_("%(flag)s fields: %(fields)s", flag=names[flag], fields=", ".join(sorted(by_flag[flag]))))
            for operations, domain in rules['domains'].get(model, ()):
                rows.append(Markup('%s <code>%s</code>') % (
                    _("Only records matching (for %s):", ", ".join(OPERATION_LABELS[op] for op in sorted(operations))),
                    domain))
            if rules['elements'].get(model) and model in self.env:
                known = {e['key']: e for e in self.env['acs.element.rule'].sudo().get_view_elements(model)}
                kinds = {'button': _("Buttons"), 'smart': _("Smart buttons"), 'page': _("Tabs"),
                         'link': _("Links"), 'filter': _("Filters"), 'groupby': _("Group by")}
                by_kind = {}
                for key in sorted(rules['elements'][model]):
                    kind, name = key.split(':', 1)
                    by_kind.setdefault(kind, []).append(known[key]['label'] if key in known else name)
                for kind, labels_ in by_kind.items():
                    rows.append(_("Hidden %(kind)s: %(names)s", kind=kinds.get(kind, kind).lower(), names=", ".join(labels_)))
            count += len(rows)
            section(model_label(model), rows)

        return Markup('<div class="acs-ea">%s</div>') % Markup().join(out), count
