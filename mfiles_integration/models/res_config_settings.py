# -*- coding: utf-8 -*-
from odoo import models, fields, api


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    mfiles_default_server_url = fields.Char(
        string='Default M-Files Server URL',
        help='Default server URL used when creating new M-Files user configurations. Example: http://192.168.111.15/REST/',
        config_parameter='mfiles_integration.default_server_url'
    )