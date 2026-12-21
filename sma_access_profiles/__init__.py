from . import controllers
from . import models
from . import wizard


def _uninstall_hook(env):
    env['ir.config_parameter'].sudo().search([('key', '=like', 'sma_access_profiles.%')]).unlink()
