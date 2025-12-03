# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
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
        ('upload', 'Upload'),
    ], string='Current Step', default='vault', required=True)
    
    # User config
    config_id = fields.Many2one('mfiles.user.config', string='M-Files Config', readonly=True)
    
    # File data
    file_name = fields.Char(string='File Name')
    file_data = fields.Binary(string='File', attachment=False)
    file_size = fields.Integer(string='File Size (bytes)', compute='_compute_file_size')
    
    # Step 1: Vaults
    vault_selection = fields.Selection(
        selection='_get_vault_selection',
        string='Select Vault',
        required=True
    )
    vaults_json = fields.Text(string='Vaults JSON Cache')
    
    # Step 2: Object Types
    selected_object_type_id = fields.Integer(string='Selected Object Type ID')
    selected_object_type_name = fields.Char(string='Selected Object Type Name')
    object_type_line_ids = fields.One2many(
        'mfiles.upload.wizard.object.type.line',
        'wizard_id',
        string='Object Types'
    )

    # Step 3: Classes
    selected_class_id = fields.Integer(string='Selected Class ID')
    selected_class_name = fields.Char(string='Selected Class Name')
    class_line_ids = fields.One2many(
        'mfiles.upload.wizard.class.line',
        'wizard_id',
        string='Classes'
    )

    # Step 4: Properties
    property_line_ids = fields.One2many(
        'mfiles.upload.wizard.property.line',
        'wizard_id',
        string='Properties'
    )
        
    @api.model
    def default_get(self, fields_list):
        """Get file data from context and fetch vaults"""
        res = super().default_get(fields_list)
        
        _logger.info("=== M-Files Upload Wizard ===")
        
        # Get user's config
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
        
        res['config_id'] = config.id
        _logger.info(f"✓ Config loaded: {config.user_id.name}")
        
        # Get vaults - fetch if not available
        vaults = []
        if config.vault_list:
            try:
                vaults = json.loads(config.vault_list)
                _logger.info(f"✓ Using cached vaults: {len(vaults)}")
            except:
                _logger.warning("Failed to parse cached vaults, will fetch fresh")
        
        if not vaults:
            _logger.info("No cached vaults, fetching from M-Files...")
            try:
                vaults = config.fetch_vaults()
                _logger.info(f"✓ Fetched {len(vaults)} vaults")
            except Exception as e:
                raise ValidationError(_(
                    "Failed to load vaults.\n\n"
                    "Error: %s"
                ) % str(e))
        
        if not vaults:
            raise ValidationError(_("No vaults available."))
        
        res['vaults_json'] = json.dumps(vaults)
        
        # File data from JavaScript
        if 'default_file_data' in self.env.context:
            res['file_data'] = self.env.context['default_file_data']
            _logger.info("✓ File data received")
        
        if 'default_file_name' in self.env.context:
            res['file_name'] = self.env.context['default_file_name']
            _logger.info(f"✓ File name: {res['file_name']}")
        
        return res
    
    @api.model
    def _get_vault_selection(self):
        """Return vault selection options"""
        wizard_id = self.env.context.get('active_id') or self.env.context.get('default_id')
        if wizard_id:
            wizard = self.browse(wizard_id)
            if wizard.exists() and wizard.vaults_json:
                try:
                    vaults = json.loads(wizard.vaults_json)
                    return [(v['GUID'], v['Name']) for v in vaults]
                except:
                    pass
        
        # Fallback
        config = self.env['mfiles.user.config'].search([
            ('user_id', '=', self.env.user.id),
            ('company_id', '=', self.env.company.id)
        ], limit=1)
        
        if config and config.vault_list:
            try:
                vaults = json.loads(config.vault_list)
                return [(v['GUID'], v['Name']) for v in vaults]
            except:
                pass
        
        return []
    
    @api.depends('file_data')
    def _compute_file_size(self):
        """Calculate file size"""
        for wizard in self:
            if wizard.file_data:
                try:
                    import base64
                    # Handle both base64 string and bytes
                    if isinstance(wizard.file_data, str):
                        wizard.file_size = len(base64.b64decode(wizard.file_data))
                    elif isinstance(wizard.file_data, bytes):
                        wizard.file_size = len(wizard.file_data)
                    else:
                        wizard.file_size = 0
                except Exception as e:
                    _logger.error(f"Failed to compute file size: {e}")
                    wizard.file_size = 0
            else:
                wizard.file_size = 0


    def _upload_to_mfiles(self):
        """Upload file and metadata to M-Files"""
        self.ensure_one()
        
        try:
            _logger.info("=== Starting M-Files Upload ===")
            
            # Step 1: Upload file bytes
            upload_id = self.config_id.upload_file(
                self.vault_selection,
                self.file_data,
                self.file_name
            )
            
            # Step 2: Build property values
            property_values = self._build_property_values()
            
            # Step 3: Create object with metadata
            result = self.config_id.create_object(
                self.vault_selection,
                self.selected_object_type_id,
                self.selected_class_id,
                property_values,
                upload_id,
                self.file_name,
                self.file_size  # ← ADD THIS LINE
            )
            
            obj_id = result.get('ObjVer', {}).get('ID')
            
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('✓ Upload Successful'),
                    'message': _('Document uploaded to M-Files.\n\nObject ID: %s') % obj_id,
                    'type': 'success',
                    'sticky': False,
                }
            }
            
        except Exception as e:
            _logger.exception("Upload failed")
            raise ValidationError(_("Upload failed.\n\nError: %s") % str(e))
        
    def _build_property_values(self):
        """Build property values array for M-Files API"""
        self.ensure_one()
        
        property_values = []
        
        # REQUIRED: Add Class property (Property 100)
        property_values.append({
            "PropertyDef": 100,
            "TypedValue": {
                "DataType": 9,
                "Lookup": {
                    "Item": self.selected_class_id,
                    "Version": -1
                }
            }
        })
        
        # REQUIRED: Add Name/Title property (Property 0) - use filename
        import os
        file_title = os.path.splitext(self.file_name)[0]
        property_values.append({
            "PropertyDef": 0,
            "TypedValue": {
                "DataType": 1,
                "Value": file_title
            }
        })
        
        # Add user-filled properties
        for prop_line in self.property_line_ids:
            prop_value = self._build_property_value(prop_line)
            if prop_value:
                property_values.append(prop_value)
        
        _logger.info(f"Built {len(property_values)} property values")
        
        return property_values


    def _build_property_value(self, prop_line):
        """Build a single property value based on its data type"""
        
        data_type = prop_line.data_type
        
        # DataType 1: Text
        if data_type == 1:
            if not prop_line.value_text:
                return None
            return {
                "PropertyDef": prop_line.property_id,
                "TypedValue": {
                    "DataType": 1,
                    "Value": prop_line.value_text
                }
            }
        
        # DataType 2 or 3: Number (Integer or Real)
        elif data_type in [2, 3]:
            if prop_line.value_number == 0 and not prop_line.is_required:
                return None
            return {
                "PropertyDef": prop_line.property_id,
                "TypedValue": {
                    "DataType": data_type,
                    "Value": prop_line.value_number
                }
            }
        
        # DataType 5: Date
        elif data_type == 5:
            if not prop_line.value_date:
                return None
            return {
                "PropertyDef": prop_line.property_id,
                "TypedValue": {
                    "DataType": 5,
                    "Value": prop_line.value_date.strftime('%Y-%m-%d')
                }
            }
        
        # DataType 7: DateTime
        elif data_type == 7:
            if not prop_line.value_datetime:
                return None
            return {
                "PropertyDef": prop_line.property_id,
                "TypedValue": {
                    "DataType": 7,
                    "Value": prop_line.value_datetime.strftime('%Y-%m-%dT%H:%M:%SZ')
                }
            }
        
        # DataType 8: Boolean
        elif data_type == 8:
            return {
                "PropertyDef": prop_line.property_id,
                "TypedValue": {
                    "DataType": 8,
                    "Value": prop_line.value_boolean
                }
            }
        
        # DataType 9: Single-select Lookup
        elif data_type == 9:
            if not prop_line.value_lookup_id:
                return None
            return {
                "PropertyDef": prop_line.property_id,
                "TypedValue": {
                    "DataType": 9,
                    "Lookup": {
                        "Item": prop_line.value_lookup_id,
                        "Version": -1
                    }
                }
            }
        
        # DataType 10: Multi-select Lookup
        elif data_type == 10:
            if not prop_line.value_lookup_id:
                return None
            return {
                "PropertyDef": prop_line.property_id,
                "TypedValue": {
                    "DataType": 10,
                    "Lookups": [{
                        "Item": prop_line.value_lookup_id,
                        "Version": -1
                    }]
                }
            }
        
        # DataType 13: Text (multi-line)
        elif data_type == 13:
            if not prop_line.value_text:
                return None
            return {
                "PropertyDef": prop_line.property_id,
                "TypedValue": {
                    "DataType": 13,
                    "Value": prop_line.value_text
                }
            }
        
        else:
            _logger.warning(f"Unsupported data type {data_type} for property {prop_line.property_id}")
            return None
    
    def action_next(self):
        """Move to next step"""
        self.ensure_one()
        
        if self.current_step == 'vault':
            if not self.vault_selection:
                raise ValidationError(_("Please select a vault"))
            return self._load_object_types()
        
        elif self.current_step == 'object_type':
            if self.selected_object_type_id is False or self.selected_object_type_id is None:
                raise ValidationError(_("Please select an object type"))
            return self._load_classes()
        
        elif self.current_step == 'class':
            if self.selected_class_id is False or self.selected_class_id is None:
                raise ValidationError(_("Please select a class"))
            return self._load_properties()
        
        elif self.current_step == 'properties':
            # Validate required fields
            self._validate_properties()
            
            # Upload to M-Files
            return self._upload_to_mfiles()
        
    def action_previous(self):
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
            _logger.info(f"=== Loading Object Types ===")
            _logger.info(f"Vault: {self.vault_selection}")
            
            object_types = self.config_id.get_object_types(self.vault_selection)
            
            if not object_types:
                raise ValidationError(_("No object types found in this vault"))
            
            # Clear existing lines
            self.object_type_line_ids.unlink()
            
            # Create line for each object type (filter out empty names)
            for ot in object_types:
                # Skip if no name
                if not ot.get('Name') or not ot['Name'].strip():
                    continue
                    
                self.env['mfiles.upload.wizard.object.type.line'].create({
                    'wizard_id': self.id,
                    'object_type_id': ot['ID'],
                    'object_type_name': ot['Name'],
                })
            
            self.write({'current_step': 'object_type'})
            
            _logger.info(f"✓ Created {len(self.object_type_line_ids)} object type lines")
            
            return self._reopen_wizard()
            
        except Exception as e:
            _logger.exception("Failed to load object types")
            raise ValidationError(_("Failed to load object types:\n\n%s") % str(e))
        

    def action_select_object_type(self, object_type_id, object_type_name):
        """Select an object type"""
        self.ensure_one()
        self.write({
            'selected_object_type_id': object_type_id,
            'selected_object_type_name': object_type_name,
        })
        return self._reopen_wizard()
    

    def _load_classes(self):
        """Load classes for selected object type"""
        self.ensure_one()
        
        try:
            _logger.info(f"=== Loading Classes ===")
            _logger.info(f"Vault: {self.vault_selection}")
            _logger.info(f"Object Type: {self.selected_object_type_id}")
            
            classes = self.config_id.get_classes(self.vault_selection, self.selected_object_type_id)
            
            if not classes:
                raise ValidationError(_("No classes found for this object type"))
            
            # Clear existing lines
            self.class_line_ids.unlink()
            
            # Create line for each class (filter out empty names)
            for cls in classes:
                if not cls.get('Name') or not cls['Name'].strip():
                    continue
                    
                self.env['mfiles.upload.wizard.class.line'].create({
                    'wizard_id': self.id,
                    'class_id': cls['ID'],
                    'class_name': cls['Name'],
                })
            
            self.write({'current_step': 'class'})
            
            _logger.info(f"✓ Created {len(self.class_line_ids)} class lines")
            
            return self._reopen_wizard()
            
        except Exception as e:
            _logger.exception("Failed to load classes")
            raise ValidationError(_("Failed to load classes:\n\n%s") % str(e))

    def action_select_class(self, class_id, class_name):
        """Select a class"""
        self.ensure_one()
        self.write({
            'selected_class_id': class_id,
            'selected_class_name': class_name,
        })
        return self._reopen_wizard()
    
    def _load_properties(self):
        """Load properties for selected class"""
        self.ensure_one()
        
        # Known audit/system properties that M-Files sets automatically during upload
        AUDIT_PROPERTIES = {
            20,  # Created
            21,  # Last modified
            22,  # Single file
            23,  # Last modified by
            24,  # Status changed
            25,  # Created by
            30,  # Size on server (this version)
            31,  # Size on server (all versions)
            32,  # Marked for archiving
            89,  # Object changed
        }
        
        try:
            _logger.info(f"=== Loading Properties ===")
            _logger.info(f"Vault: {self.vault_selection}")
            _logger.info(f"Class: {self.selected_class_id}")
            
            # Get class details with associated properties
            class_details = self.config_id.get_class_details(self.vault_selection, self.selected_class_id)
            
            if not class_details:
                raise ValidationError(_("Failed to get class details"))
            
            associated_props = class_details.get('AssociatedPropertyDefs', [])
            
            if not associated_props:
                raise ValidationError(_("No properties defined for this class"))
            
            # Get all property definitions for the vault (for metadata lookup)
            all_properties = self.config_id.get_property_definitions(self.vault_selection)
            property_dict = {prop['ID']: prop for prop in all_properties}
            
            # Clear existing lines
            self.property_line_ids.unlink()
            
            # Cache for owner value lists (to avoid fetching multiple times)
            owner_cache = {}
            
            sequence = 10
            # Create line for each property associated with this class
            for assoc_prop in associated_props:
                prop_id = assoc_prop.get('PropertyDef')
                
                if not prop_id or prop_id not in property_dict:
                    continue
                
                prop_def = property_dict[prop_id]
                
                # Skip audit properties (highest priority)
                if prop_id in AUDIT_PROPERTIES:
                    _logger.info(f"Skipping audit property: {prop_id} ({prop_def.get('Name')})")
                    continue
                
                # Skip automatic properties (M-Files will set these)
                if prop_def.get('Automatic', False):
                    _logger.info(f"Skipping automatic property: {prop_id} ({prop_def.get('Name')})")
                    continue
                
                # INCLUDE everything else, even if UpdateType = 0 (read-only)
                
                data_type = prop_def.get('DataType', 1)
                
                _logger.info(f"✓ Loading property {prop_id}: {prop_def.get('Name')} (DataType: {data_type}, UpdateType: {prop_def.get('UpdateType')})")
                
                # Create property line
                prop_line = self.env['mfiles.upload.wizard.property.line'].create({
                    'wizard_id': self.id,
                    'sequence': sequence,
                    'property_id': prop_id,
                    'property_name': prop_def.get('Name', 'Unknown'),
                    'data_type': data_type,
                    'is_required': assoc_prop.get('Required', False),
                })
                
                # Load lookup items immediately if it's a lookup field
                if data_type in [9, 10]:  # Lookup or Multi-select lookup
                    valuelist_id = prop_def.get('ValueList')
                    if valuelist_id:
                        try:
                            items = self.config_id.get_value_list_items(self.vault_selection, valuelist_id)
                            _logger.info(f"  ✓ Loaded {len(items)} lookup items for property {prop_id}")
                            
                            # Check if items have owners (hierarchical value list)
                            has_owners = items and items[0].get('HasOwner', False)
                            owner_lookup = {}
                            
                            if has_owners:
                                # Get unique owner IDs
                                owner_ids = set(item.get('OwnerID') for item in items if item.get('OwnerID'))
                                
                                # Try to find the owner property in associated properties
                                # Usually it's the property that comes before this one
                                owner_prop_id = None
                                owner_valuelist_id = None
                                
                                # Look for owner property definition - M-Files might specify it
                                # Otherwise, we'll scan associated properties for lookup fields
                                for other_assoc in associated_props:
                                    other_id = other_assoc.get('PropertyDef')
                                    if other_id and other_id in property_dict:
                                        other_def = property_dict[other_id]
                                        if other_def.get('DataType') in [9, 10]:  # It's also a lookup
                                            other_valuelist = other_def.get('ValueList')
                                            # Check if this valuelist is already cached
                                            if other_valuelist and other_valuelist not in owner_cache:
                                                # Fetch it to see if it contains our owner IDs
                                                try:
                                                    potential_owners = self.config_id.get_value_list_items(
                                                        self.vault_selection, 
                                                        other_valuelist
                                                    )
                                                    # Cache it
                                                    owner_cache[other_valuelist] = {
                                                        item['ID']: item['Name'] 
                                                        for item in potential_owners
                                                    }
                                                    
                                                    # Check if this list contains our owner IDs
                                                    cached_ids = set(owner_cache[other_valuelist].keys())
                                                    if owner_ids.issubset(cached_ids):
                                                        owner_lookup = owner_cache[other_valuelist]
                                                        _logger.info(f"  ✓ Found owner property {other_id} ({other_def.get('Name')}) for hierarchical list")
                                                        break
                                                except:
                                                    pass
                                
                                # If we still don't have owner lookup, just use DisplayID
                                if not owner_lookup:
                                    _logger.warning(f"  ⚠ Could not resolve owner names for property {prop_id}, using DisplayID")
                            
                            # Create lookup items with proper display names
                            for item in items:
                                display_name = item['Name']
                                
                                if has_owners and item.get('OwnerID'):
                                    owner_id = item['OwnerID']
                                    if owner_lookup and owner_id in owner_lookup:
                                        # Show name with owner name
                                        display_name = f"{item['Name']} ({owner_lookup[owner_id]})"
                                    elif item.get('DisplayID'):
                                        # Fallback to DisplayID
                                        display_name = f"{item['Name']} ({item['DisplayID']})"
                                
                                self.env['mfiles.upload.wizard.lookup.item'].create({
                                    'property_line_id': prop_line.id,
                                    'item_id': item['ID'],
                                    'item_name': display_name,
                                })
                                
                        except Exception as e:
                            _logger.error(f"Failed to get lookup items for property {prop_id}: {e}")
                
                sequence += 10
            
            self.write({'current_step': 'properties'})
            
            _logger.info(f"✓ Created {len(self.property_line_ids)} property lines")
            
            return self._reopen_wizard()
            
        except Exception as e:
            _logger.exception("Failed to load properties")
            raise ValidationError(_("Failed to load properties:\n\n%s") % str(e))

    def _validate_properties(self):
        """Validate that all required properties are filled"""
        self.ensure_one()
        
        errors = []
        for prop_line in self.property_line_ids:
            if prop_line.is_required and not prop_line.has_value:
                errors.append(prop_line.property_name)
        
        if errors:
            raise ValidationError(_(
                "Please fill all required fields:\n\n• %s"
            ) % "\n• ".join(errors))
    
    def _reopen_wizard(self):
        """Reopen wizard with current state"""
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mfiles.upload.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'context': dict(self.env.context, active_id=self.id, default_id=self.id),
        }


class MFilesUploadWizardObjectTypeLine(models.TransientModel):
    _name = 'mfiles.upload.wizard.object.type.line'
    _description = 'Object Type Selection Line'
    
    wizard_id = fields.Many2one('mfiles.upload.wizard', required=True, ondelete='cascade')
    object_type_id = fields.Integer(string='ID')
    object_type_name = fields.Char(string='Name')
    is_selected = fields.Boolean(compute='_compute_is_selected', string='Selected')
    
    @api.depends('wizard_id.selected_object_type_id', 'object_type_id')
    def _compute_is_selected(self):
        for line in self:
            line.is_selected = line.object_type_id == line.wizard_id.selected_object_type_id
    
    def action_select(self):
        """Select this object type"""
        self.ensure_one()
        return self.wizard_id.action_select_object_type(
            self.object_type_id,
            self.object_type_name
        )
    


class MFilesUploadWizardClassLine(models.TransientModel):
    _name = 'mfiles.upload.wizard.class.line'
    _description = 'Class Selection Line'
    
    wizard_id = fields.Many2one('mfiles.upload.wizard', required=True, ondelete='cascade')
    class_id = fields.Integer(string='ID')
    class_name = fields.Char(string='Name')
    is_selected = fields.Boolean(compute='_compute_is_selected', string='Selected')
    
    @api.depends('wizard_id.selected_class_id', 'class_id')
    def _compute_is_selected(self):
        for line in self:
            line.is_selected = line.class_id == line.wizard_id.selected_class_id
    
    def action_select(self):
        """Select this class"""
        self.ensure_one()
        return self.wizard_id.action_select_class(
            self.class_id,
            self.class_name
        )
    

class MFilesUploadWizardPropertyLine(models.TransientModel):
    _name = 'mfiles.upload.wizard.property.line'
    _description = 'Property Line'
    _order = 'sequence, id'
    
    wizard_id = fields.Many2one('mfiles.upload.wizard', required=True, ondelete='cascade')
    sequence = fields.Integer(default=10)
    
    # Property metadata
    property_id = fields.Integer(string='Property ID', required=True)
    property_name = fields.Char(string='Property', required=True)
    data_type = fields.Integer(string='Data Type')
    is_required = fields.Boolean(string='Required')
    
    # Value fields for different types
    value_text = fields.Char(string='Value')
    value_number = fields.Float(string='Value')
    value_date = fields.Date(string='Value')
    value_datetime = fields.Datetime(string='Value')
    value_boolean = fields.Boolean(string='Value')
    value_lookup_id = fields.Integer(string='Lookup ID')
    value_lookup_name = fields.Char(string='Lookup Value', compute='_compute_lookup_name', store=True)
    
    # For lookup fields
    lookup_item_ids = fields.One2many(
        'mfiles.upload.wizard.lookup.item',
        'property_line_id',
        string='Lookup Items'
    )
    
    # Display
    field_type = fields.Selection([
        ('text', 'Text'),
        ('number', 'Number'),
        ('date', 'Date'),
        ('datetime', 'Date & Time'),
        ('boolean', 'Yes/No'),
        ('lookup', 'Selection'),
    ], compute='_compute_field_type', string='Type', store=True)
    
    display_value = fields.Char(compute='_compute_display_value', string='Value')
    has_value = fields.Boolean(compute='_compute_has_value', string='Filled')
    
    @api.depends('data_type')
    def _compute_field_type(self):
        """Determine field type for display"""
        type_map = {
            1: 'text',
            2: 'number',
            3: 'number',
            5: 'date',
            7: 'datetime',
            8: 'boolean',
            9: 'lookup',
            10: 'lookup',
            13: 'text',
        }
        for line in self:
            line.field_type = type_map.get(line.data_type, 'text')
    
    @api.depends('value_lookup_id', 'lookup_item_ids')
    def _compute_lookup_name(self):
        """Get lookup display name from ID"""
        for line in self:
            if line.value_lookup_id and line.lookup_item_ids:
                for item in line.lookup_item_ids:
                    if item.item_id == line.value_lookup_id:
                        line.value_lookup_name = item.item_name
                        break
                else:
                    line.value_lookup_name = f"ID: {line.value_lookup_id}"
            else:
                line.value_lookup_name = False
    
    @api.depends('value_text', 'value_number', 'value_date', 'value_datetime', 
                 'value_boolean', 'value_lookup_name', 'field_type')
    def _compute_display_value(self):
        """Get display value based on field type"""
        for line in self:
            if line.field_type == 'text':
                line.display_value = line.value_text or ''
            elif line.field_type == 'number':
                line.display_value = str(line.value_number) if line.value_number else ''
            elif line.field_type == 'date':
                line.display_value = str(line.value_date) if line.value_date else ''
            elif line.field_type == 'datetime':
                line.display_value = str(line.value_datetime) if line.value_datetime else ''
            elif line.field_type == 'boolean':
                line.display_value = 'Yes' if line.value_boolean else 'No'
            elif line.field_type == 'lookup':
                line.display_value = line.value_lookup_name or ''
            else:
                line.display_value = ''
    
    @api.depends('value_text', 'value_number', 'value_date', 'value_datetime',
                 'value_boolean', 'value_lookup_id', 'field_type')
    def _compute_has_value(self):
        """Check if property has a value"""
        for line in self:
            if line.field_type == 'text':
                line.has_value = bool(line.value_text)
            elif line.field_type == 'number':
                line.has_value = line.value_number != 0
            elif line.field_type == 'date':
                line.has_value = bool(line.value_date)
            elif line.field_type == 'datetime':
                line.has_value = bool(line.value_datetime)
            elif line.field_type == 'boolean':
                line.has_value = True
            elif line.field_type == 'lookup':
                line.has_value = bool(line.value_lookup_id)
            else:
                line.has_value = bool(line.value_text)
    
    def action_open_form(self):
        """Open form view to edit this property"""
        self.ensure_one()
        
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mfiles.upload.wizard.property.line',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'context': dict(self.env.context, 
                        wizard_id=self.wizard_id.id,
                        no_destroy_parent=True),
        }
    

    def action_close_form(self):
        """Close the property form and return to parent wizard"""
        self.ensure_one()
        
        # Close this popup and re-open the parent wizard
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mfiles.upload.wizard',
            'res_id': self.wizard_id.id,
            'view_mode': 'form',
            'target': 'new',
            'context': dict(self.env.context, 
                        active_id=self.wizard_id.id, 
                        default_id=self.wizard_id.id),
        }


class MFilesUploadWizardLookupItem(models.TransientModel):
    _name = 'mfiles.upload.wizard.lookup.item'
    _description = 'Lookup Item'
    _order = 'item_name'
    
    property_line_id = fields.Many2one('mfiles.upload.wizard.property.line', required=True, ondelete='cascade')
    item_id = fields.Integer(string='ID', required=True)
    item_name = fields.Char(string='Name', required=True)
    
    def action_select(self):
        """Select this lookup item"""
        self.ensure_one()
        
        # Save the selection
        self.property_line_id.write({
            'value_lookup_id': self.item_id,
        })
        
        # Re-open the property form to show the selection
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mfiles.upload.wizard.property.line',
            'res_id': self.property_line_id.id,
            'view_mode': 'form',
            'target': 'new',
            'context': dict(self.env.context),
        }