from . import controllers
from . import models
from . import wizard


def _uninstall_hook(env):
    env['ir.config_parameter'].sudo().search([('key', '=like', 'access_control_studio.%')]).unlink()
