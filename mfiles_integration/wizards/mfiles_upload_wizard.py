# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
import requests
import logging
import json
import base64

_logger = logging.getLogger(__name__)


class MFilesUploadWizard(models.TransientModel):
    _name = 'mfiles.upload.wizard'
    _description = 'M-Files Document Upload Wizard'

    # Step tracking
    current_step = fields.Selection([
        ('vault', 'Select Vault'),
        ('object_type', 'Select Object Type'),
        ('class', 'Select Class'),
        ('properties', 'Fill Properties'),
        ('upload', 'Upload & Review'),
    ], string='Current Step', default='vault', required=True)
    
    # User configuration
    config_id = fields.Many2one('mfiles.user.config', string='M-Files Config', 
                                required=True, readonly=True)
    
    # Step 1: Vault Selection
    vault_selection = fields.Selection(
        selection='_get_vault_selection',
        string='Select Vault',
        required=True
    )
    vault_guid = fields.Char(string='Vault GUID', compute='_compute_vault_info', store=True)
    vault_name = fields.Char(string='Vault Name', compute='_compute_vault_info', store=True)
    
    # Step 2: Object Type Selection  
    object_type_selection = fields.Selection(
        selection='_get_object_type_selection',
        string='Select Object Type'
    )
    object_type_id = fields.Integer(string='Object Type ID', compute='_compute_object_type_info', store=True)
    object_type_name = fields.Char(string='Object Type Name', compute='_compute_object_type_info', store=True)
    
    # Step 3: Class Selection
    class_selection = fields.Selection(
        selection='_get_class_selection',
        string='Select Class'
    )
    class_id = fields.Integer(string='Class ID', compute='_compute_class_info', store=True)
    class_name = fields.Char(string='Class Name', compute='_compute_class_info', store=True)
    
    # Cache for metadata
    vault_list_cache = fields.Text(string='Vault List Cache')
    object_types_cache = fields.Text(string='Object Types Cache')
    classes_cache = fields.Text(string='Classes Cache')
    properties_cache = fields.Text(string='Properties Cache')
    
    # Step 4: Properties (simplified - just show as text for now)
    property_display = fields.Html(string='Properties', readonly=True)
    
    # File Upload
    file_name = fields.Char(string='File Name', required=True)
    file_data = fields.Binary(string='File', required=True, attachment=False)
    file_size = fields.Integer(string='File Size (bytes)', compute='_compute_file_size', store=True)
    
    # Upload Result
    upload_status = fields.Text(string='Upload Status', readonly=True)
    
    @api.model
    def default_get(self, fields_list):
        """Initialize wizard with user's M-Files config"""
        res = super().default_get(fields_list)
        
        # Get user's M-Files configuration
        config = self.env['mfiles.user.config'].search([
            ('user_id', '=', self.env.user.id),
            ('company_id', '=', self.env.company.id)
        ], limit=1)
        
        if not config:
            raise ValidationError(_(
                "M-Files configuration not found.\n\n"
                "Please go to M-Files → Configuration → My M-Files Settings\n"
                "and set up your connection first."
            ))
        
        if not config.is_connected or not config.vault_list:
            raise ValidationError(_(
                "M-Files not connected.\n\n"
                "Please test connection and get vaults first."
            ))
        
        res['config_id'] = config.id
        res['vault_list_cache'] = config.vault_list
        
        return res
    
    @api.model
    def _get_vault_selection(self):
        """Return vault selection options"""
        if not self.vault_list_cache:
            return []
        
        try:
            vaults = json.loads(self.vault_list_cache)
            return [(v['GUID'], v['Name']) for v in vaults]
        except:
            return []
    
    @api.depends('vault_selection')
    def _compute_vault_info(self):
        """Extract vault GUID and name from selection"""
        for wizard in self:
            if wizard.vault_selection and wizard.vault_list_cache:
                try:
                    vaults = json.loads(wizard.vault_list_cache)
                    for vault in vaults:
                        if vault['GUID'] == wizard.vault_selection:
                            wizard.vault_guid = vault['GUID']
                            wizard.vault_name = vault['Name']
                            break
                except:
                    wizard.vault_guid = False
                    wizard.vault_name = False
            else:
                wizard.vault_guid = False
                wizard.vault_name = False
    
    @api.model
    def _get_object_type_selection(self):
        """Return object type selection options"""
        if not self.object_types_cache:
            return []
        
        try:
            object_types = json.loads(self.object_types_cache)
            return [(str(ot['ID']), ot['Name']) for ot in object_types]
        except:
            return []
    
    @api.depends('object_type_selection')
    def _compute_object_type_info(self):
        """Extract object type ID and name"""
        for wizard in self:
            if wizard.object_type_selection and wizard.object_types_cache:
                try:
                    object_types = json.loads(wizard.object_types_cache)
                    for ot in object_types:
                        if str(ot['ID']) == wizard.object_type_selection:
                            wizard.object_type_id = ot['ID']
                            wizard.object_type_name = ot['Name']
                            break
                except:
                    wizard.object_type_id = False
                    wizard.object_type_name = False
            else:
                wizard.object_type_id = False
                wizard.object_type_name = False
    
    @api.model
    def _get_class_selection(self):
        """Return class selection options"""
        if not self.classes_cache:
            return []
        
        try:
            classes = json.loads(self.classes_cache)
            return [(str(c['ID']), c['Name']) for c in classes]
        except:
            return []
    
    @api.depends('class_selection')
    def _compute_class_info(self):
        """Extract class ID and name"""
        for wizard in self:
            if wizard.class_selection and wizard.classes_cache:
                try:
                    classes = json.loads(wizard.classes_cache)
                    for c in classes:
                        if str(c['ID']) == wizard.class_selection:
                            wizard.class_id = c['ID']
                            wizard.class_name = c['Name']
                            break
                except:
                    wizard.class_id = False
                    wizard.class_name = False
            else:
                wizard.class_id = False
                wizard.class_name = False
    
    @api.depends('file_data')
    def _compute_file_size(self):
        """Calculate file size"""
        for wizard in self:
            if wizard.file_data:
                wizard.file_size = len(base64.b64decode(wizard.file_data))
            else:
                wizard.file_size = 0
    
    def action_next_step(self):
        """Move to next step"""
        self.ensure_one()
        
        if self.current_step == 'vault':
            if not self.vault_selection:
                raise ValidationError(_("Please select a vault"))
            return self._load_object_types()
            
        elif self.current_step == 'object_type':
            if not self.object_type_selection:
                raise ValidationError(_("Please select an object type"))
            return self._load_classes()
            
        elif self.current_step == 'class':
            if not self.class_selection:
                raise ValidationError(_("Please select a class"))
            return self._load_properties()
            
        elif self.current_step == 'properties':
            return self._show_upload()
            
        elif self.current_step == 'upload':
            return self.action_upload_to_mfiles()
    
    def action_previous_step(self):
        """Go back to previous step"""
        self.ensure_one()
        
        step_order = ['vault', 'object_type', 'class', 'properties', 'upload']
        current_idx = step_order.index(self.current_step)
        
        if current_idx > 0:
            self.write({'current_step': step_order[current_idx - 1]})
        
        return self._reopen_wizard()
    
    def _load_object_types(self):
        """Load object types for selected vault"""
        self.ensure_one()
        
        try:
            object_types = self.config_id.get_object_types(self.vault_guid)
            
            self.write({
                'object_types_cache': json.dumps(object_types),
                'current_step': 'object_type',
            })
            
            return self._reopen_wizard()
            
        except Exception as e:
            raise ValidationError(_("Failed to load object types:\n\n%s") % str(e))
    
    def _load_classes(self):
        """Load classes for selected object type"""
        self.ensure_one()
        
        try:
            classes = self.config_id.get_classes(self.vault_guid, self.object_type_id)
            
            if not classes:
                raise ValidationError(_(
                    "No classes found for this object type.\n\n"
                    "Please select a different object type."
                ))
            
            self.write({
                'classes_cache': json.dumps(classes),
                'current_step': 'class',
            })
            
            return self._reopen_wizard()
            
        except Exception as e:
            raise ValidationError(_("Failed to load classes:\n\n%s") % str(e))
    
    def _load_properties(self):
        """Load properties for selected class"""
        self.ensure_one()
        
        try:
            # Get class details
            class_details = self.config_id.get_class_details(self.vault_guid, self.class_id)
            
            # Get all properties
            all_properties = self.config_id.get_property_definitions(self.vault_guid)
            
            # Filter to class properties
            property_dict = {prop['ID']: prop for prop in all_properties}
            associated_props = class_details.get('AssociatedPropertyDefs', [])
            
            # Build HTML display
            html_parts = ['<table class="table table-sm">']
            html_parts.append('<tr><th>Property</th><th>Type</th><th>Required</th></tr>')
            
            for assoc in associated_props[:10]:  # Show first 10 for now
                prop_id = assoc['PropertyDef']
                if prop_id in property_dict:
                    prop = property_dict[prop_id]
                    required = '✓' if assoc.get('Required') else ''
                    data_type = prop.get('DataType', 'Unknown')
                    html_parts.append(
                        f'<tr><td>{prop["Name"]}</td>'
                        f'<td>Type {data_type}</td>'
                        f'<td>{required}</td></tr>'
                    )
            
            html_parts.append('</table>')
            html_parts.append(f'<p class="text-muted">Showing {min(10, len(associated_props))} of {len(associated_props)} properties</p>')
            
            self.write({
                'properties_cache': json.dumps(associated_props),
                'property_display': ''.join(html_parts),
                'current_step': 'properties',
            })
            
            return self._reopen_wizard()
            
        except Exception as e:
            _logger.exception("Failed to load properties")
            raise ValidationError(_("Failed to load properties:\n\n%s") % str(e))
    
    def _show_upload(self):
        """Show upload step"""
        self.ensure_one()
        self.write({'current_step': 'upload'})
        return self._reopen_wizard()
    
    def action_upload_to_mfiles(self):
        """Upload document to M-Files"""
        self.ensure_one()
        
        if not self.file_data or not self.file_name:
            raise ValidationError(_("Please attach a file"))
        
        try:
            # Placeholder for now
            self.write({
                'upload_status': _(
                    '✅ Ready to Upload!\n\n'
                    'Vault: %s\n'
                    'Object Type: %s\n'
                    'Class: %s\n'
                    'File: %s (%d bytes)\n\n'
                    'Upload logic will be implemented in Section 4G'
                ) % (
                    self.vault_name,
                    self.object_type_name,
                    self.class_name,
                    self.file_name,
                    self.file_size
                )
            })
            
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Upload Ready'),
                    'message': _('All metadata collected. Upload logic coming in Section 4G'),
                    'type': 'success',
                    'sticky': True,
                }
            }
            
        except Exception as e:
            _logger.exception("Upload failed")
            raise ValidationError(_("Upload failed:\n\n%s") % str(e))
    
    def _reopen_wizard(self):
        """Reopen wizard with current state"""
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mfiles.upload.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'context': self.env.context,
        }