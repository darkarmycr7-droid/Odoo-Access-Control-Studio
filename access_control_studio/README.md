# Access Control Studio

Restrict what users see and do in Odoo 20 Community, per user or per group, without code.

- **Author:** Shaheen Muzamil Abas
- **Support:** darkarmycr7@gmail.com
- **License:** LGPL-3
- **Price:** free

## Compatibility

- Odoo 20.0 Community.
- Depends on `base`, `web` and `mail` only, so it works with any set of apps.
- Do not install it next to another access-management module: both would change the same screens.

## Installation

1. Copy `access_control_studio` into an addons path.
2. Restart Odoo and update the Apps list.
3. Install **Access Control Studio**.
4. The administrator receives the **Access Control Studio / Administrator** role. Give it to the people who manage access.

## Access Profiles

A profile applies to:

- chosen internal users, and/or
- every internal member of chosen groups, including members through implied groups,
- in all companies, or only while one of the chosen companies is active.

Several profiles add up. A profile only ever removes access: it can never grant more than Odoo's own rights.

| Tab | Options |
|---|---|
| User & Everywhere | read-only user, block sign-in, block developer mode; no export, import, archive, duplicate or property editing in every app; hide the chatter, Send Message, Log Note or Activities |
| Menus | hide menus and sub-menus (with everything under them) |
| Models | per model: no create, edit, delete, archive, duplicate, export, import, or read-only; hidden view types; hidden server actions, wizards and reports; chatter parts |
| Fields | invisible, read-only, required, no "open record" link |
| Record Filters | a domain limiting read, edit, create and/or delete; may use `user`, `company_id`, `company_ids` |
| Buttons, Tabs & Filters | pick buttons, smart buttons, tabs, links, search filters and group-bys from the list read from the model's views |

**Effective Access** (on the menu, on each profile and on the user form) shows everything that applies to a user and which profile it comes from.

## Where each rule is enforced

| Restriction | Enforcement |
|---|---|
| Read-only user, no create/edit/delete, record filters | Server: added to `Model._access_domain`, the check Odoo runs for every read, search, create, write and delete (screens, reports, imports, RPC) |
| No archive / duplicate / export / import | Server (`write` of the active field, `copy`, `export_data`, `load`) and the menu items are hidden |
| Read-only fields | Screens, plus refused in `web_save` (form save) and `load` (import). Business methods acting as the user, such as confirming an order, may still write them. |
| Hidden menus | Server: `ir.ui.menu._visible_menu_ids` |
| Hidden view types | Server: removed from the window actions sent to the browser |
| Hidden actions/reports | Server: removed from `get_bindings` (Action and Print menus) |
| Block sign-in | Server: `_check_credentials`. Open sessions end through a session-token salt. |
| Block developer mode | Server: `ir.http._handle_debug` |
| Send Message / Log Note | Hidden, and posts to `/mail/message/post` are refused |
| Invisible/required fields, buttons, tabs, links, filters, group-bys, Activities | Screens only (`get_view` post-processing). To keep data from a user, use a record filter or Odoo groups. |

**Never restricted:**

- superuser mode;
- the superuser;
- portal and public users;
- members of **Access Control Studio / Administrator**.

So an administrator cannot lock themselves out, and the app's own menu cannot be hidden.

A read-only user can still write their personal settings, discussions, attachments (which still need write access to the record), filters, and wizards (transient models). The business records a wizard would change stay protected.

## Performance

- The rules are compiled once per user, group set and active companies, and cached (`ormcache`).
- The cache is cleared when a profile changes.
- The browser cache key (`registry_hash`) is also changed, so views and menus reload.
- Measured on a demo database with Sales, Inventory and Invoicing:

  | Operation | Without a profile | With a profile |
  |---|---|---|
  | `search` | 0.70 ms | 0.62 ms |
  | `get_view` | 14.8 ms | 14.1 ms |

## Tests

```
odoo-bin -c odoo.conf -d DB -u access_control_studio --test-tags /access_control_studio --stop-after-init
```

The 25 tests cover:

- read-only users;
- each model operation;
- record filters, including filters that use the current user;
- group targeting;
- company scope;
- administrator exemption;
- archive, duplicate, export and import;
- field rules on screens, on the server and in sub-views;
- buttons, tabs and filters;
- chatter;
- menus;
- the protection of the app's own menu;
- actions and view types;
- blocking sign-in, including ending open sessions;
- cache refresh;
- invalid filters;
- Effective Access;
- profile copies.

## Uninstall

Uninstalling removes the profiles and the module's settings. Users immediately have standard Odoo access again.
