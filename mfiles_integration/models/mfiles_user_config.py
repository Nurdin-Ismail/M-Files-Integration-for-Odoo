# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
import requests
import logging
import json
from datetime import datetime

_logger = logging.getLogger(__name__)


class MFilesUserConfig(models.Model):
    _name = 'mfiles.user.config'
    _description = 'M-Files User Configuration'
    _rec_name = 'user_id'

    user_id = fields.Many2one('res.users', string='User', required=True, 
                              default=lambda self: self.env.user, ondelete='cascade')
    company_id = fields.Many2one('res.company', string='Company', 
                                 default=lambda self: self.env.company)
    
    # M-Files Server Configuration
    server_url = fields.Char(string='M-Files Server URL',
                             help='Example: http://192.168.111.15/REST/')
    
    # Authentication
    auth_type = fields.Selection([
        ('windows', 'Windows Authentication (Active Directory)'),
        ('mfiles', 'M-Files Authentication')
    ], string='Authentication Type', default='windows', required=True)
    
    username = fields.Char(string='Username',
                          help='For Windows auth: DOMAIN\\username')
    password = fields.Char(string='Password')
    
    # Connection Status
    is_connected = fields.Boolean(string='Connected', default=False, readonly=True)
    last_connection_test = fields.Datetime(string='Last Connection Test', readonly=True)
    connection_message = fields.Text(string='Connection Status', readonly=True)
    
    # Token
    auth_token = fields.Char(string='Authentication Token', readonly=True)
    token_expiry = fields.Datetime(string='Token Expiry', readonly=True)
    
    # Vaults
    vault_list = fields.Text(string='Available Vaults', readonly=True,
                            help='JSON list of vaults from M-Files')
    
    _sql_constraints = [
        ('user_company_unique', 'unique(user_id, company_id)', 
         'Only one M-Files configuration per user per company is allowed!')
    ]

    def _normalize_url(self, url):
        """Normalize M-Files URL to end with /REST"""
        if not url:
            return False
        
        url = url.rstrip('/')
        
        if not url.endswith('/REST'):
            if '/REST' not in url:
                url = f"{url}/REST"
        
        return url

    @api.model
    def action_open_user_config(self):
        """Open or create the current user's M-Files configuration"""
        config = self.search([
            ('user_id', '=', self.env.user.id),
            ('company_id', '=', self.env.company.id)
        ], limit=1)
        
        if not config:
            # Get default server URL from settings
            default_url = self.env['ir.config_parameter'].sudo().get_param(
                'mfiles_integration.default_server_url', 
                default=''
            )
            
            config = self.create({
                'user_id': self.env.user.id,
                'company_id': self.env.company.id,
                'auth_type': 'windows',
                'server_url': default_url,
            })
            _logger.info(f"Created M-Files config for user: {self.env.user.name}")
        
        return {
            'type': 'ir.actions.act_window',
            'name': 'My M-Files Configuration',
            'res_model': 'mfiles.user.config',
            'res_id': config.id,
            'view_mode': 'form',
            'view_id': self.env.ref('mfiles_integration.view_mfiles_user_config_form').id,
            'target': 'current',
        }

    def action_test_connection(self):
        """Test authentication and get token"""
        self.ensure_one()
        
        try:
            # Validate
            if not self.server_url:
                raise ValidationError(_("Please enter the M-Files Server URL"))
            if not self.username:
                raise ValidationError(_("Please enter your username"))
            if not self.password:
                raise ValidationError(_("Please enter your password"))
            
            # Normalize URL
            server_url = self._normalize_url(self.server_url)
            
            # Build auth request
            auth_url = f"{server_url}/server/authenticationtokens"
            auth_payload = {
                "Username": self.username,
                "Password": self.password,
            }
            
            if self.auth_type == 'windows':
                auth_payload["WindowsUser"] = True
            
            _logger.info(f"=== Testing Authentication ===")
            _logger.info(f"URL: {auth_url}")
            _logger.info(f"Username: {self.username}")
            
            # Make request
            response = requests.post(
                auth_url,
                json=auth_payload,
                headers={'Content-Type': 'application/json'},
                timeout=10,
                verify=False
            )
            
            _logger.info(f"Response Status: {response.status_code}")
            _logger.info(f"Response Headers: {dict(response.headers)}")
            _logger.info(f"Response Body: {response.text}")
            
            response.raise_for_status()
            
            # Parse response
            auth_data = response.json()
            token = auth_data.get('Value')
            token_expiry = auth_data.get('ValidUntil')
            
            _logger.info(f"Token received: {token[:50]}..." if token else "No token!")
            _logger.info(f"Token expiry: {token_expiry}")
            
            if not token:
                raise ValidationError(_("No token received from M-Files"))
            
            # Clear old data and update with new
            self.write({
                'is_connected': True,
                'last_connection_test': fields.Datetime.now(),
                'connection_message': _(
                    "✅ Authentication Successful\n\n"
                    "Token obtained successfully.\n"
                    "Token expires: %s\n\n"
                    "Click 'Get Vaults' button to list available vaults."
                ) % (token_expiry or 'Unknown'),
                'auth_token': token,
                'token_expiry': token_expiry,
                'server_url': server_url,
                'vault_list': False,  # Clear old vault list
            })
            
            _logger.info(f"=== Authentication SUCCESS ===")
            
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('✅ Authentication Successful!'),
                    'message': _('Token obtained. Click "Get Vaults" to continue.'),
                    'type': 'success',
                }
            }
            
        except requests.exceptions.HTTPError as e:
            _logger.error(f"=== Authentication FAILED ===")
            _logger.error(f"HTTP Error: {e}")
            _logger.error(f"Response Status: {e.response.status_code if e.response else 'N/A'}")
            _logger.error(f"Response Body: {e.response.text if e.response else 'N/A'}")
            
            error_msg = str(e)
            try:
                error_detail = e.response.json()
                error_msg = error_detail.get('Message', str(e))
            except:
                pass
            
            self.write({
                'is_connected': False,
                'last_connection_test': fields.Datetime.now(),
                'connection_message': _(
                    "❌ Authentication Failed\n\n"
                    "HTTP Status: %s\n"
                    "Error: %s\n\n"
                    "Please check:\n"
                    "- Username format (DOMAIN\\username)\n"
                    "- Password is correct\n"
                    "- Network connection"
                ) % (e.response.status_code if e.response else 'Unknown', error_msg),
                'auth_token': False,
                'token_expiry': False,
                'vault_list': False,
            })
            raise ValidationError(_("Authentication failed: %s") % error_msg)
            
        except Exception as e:
            _logger.exception("=== Unexpected Error ===")
            self.write({
                'is_connected': False,
                'last_connection_test': fields.Datetime.now(),
                'connection_message': _("❌ Unexpected Error: %s") % str(e),
                'auth_token': False,
                'token_expiry': False,
                'vault_list': False,
            })
            raise ValidationError(_("Unexpected error: %s") % str(e))

    def action_get_vaults(self):
        """Get list of vaults using stored token"""
        self.ensure_one()
    
        try:
            if not self.auth_token:
                raise ValidationError(_(
                    "No authentication token found.\n\n"
                    "Please click 'Test Connection' first."
                ))
            
            server_url = self._normalize_url(self.server_url)
            vaults_url = f"{server_url}/server/vaults"
            
            _logger.info(f"=== Fetching Vaults ===")
            _logger.info(f"URL: {vaults_url}")
            _logger.info(f"Token: {self.auth_token[:50]}...")
            
            # Make request
            response = requests.get(
                vaults_url,
                headers={'X-Authentication': self.auth_token},
                timeout=10,
                verify=False
            )
            
            _logger.info(f"Response Status: {response.status_code}")
            _logger.info(f"Response Headers: {dict(response.headers)}")
            _logger.info(f"Response Body: {response.text}")
            
            response.raise_for_status()
            
            # Parse response
            vaults = response.json()
            
            _logger.info(f"Vaults parsed: {vaults}")
            
            if not isinstance(vaults, list):
                raise ValidationError(_("Invalid response format from M-Files"))
            
            if len(vaults) == 0:
                vault_message = "⚠️ No vaults found.\n\nUser may not have access to any vaults."
                vault_names = []
            else:
                vault_names = [v.get('Name', 'Unknown') for v in vaults]
                vault_message = f"✅ Found {len(vaults)} vault(s):\n\n" + "\n".join([f"• {name}" for name in vault_names])
            
            # Store vault list as JSON
            import json
            self.write({
                'vault_list': json.dumps(vaults, indent=2),
                'connection_message': _(
                    "✅ Vaults Retrieved Successfully\n\n"
                    "%s"
                ) % vault_message,
            })
            
            _logger.info(f"=== Vaults SUCCESS ===")
            
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('✅ Success!'),
                    'message': _('Found %d vault(s): %s') % (len(vaults), ', '.join(vault_names[:3])),
                    'type': 'success',
                }
            }
            
        except requests.exceptions.HTTPError as e:
            _logger.error(f"=== Get Vaults FAILED ===")
            _logger.error(f"HTTP Error: {e}")
            _logger.error(f"Response Status: {e.response.status_code if e.response else 'N/A'}")
            _logger.error(f"Response Body: {e.response.text if e.response else 'N/A'}")
            
            error_msg = str(e)
            status_code = e.response.status_code if e.response else 'Unknown'
            
            try:
                error_detail = e.response.json()
                error_msg = error_detail.get('Message', str(e))
                
                # Handle 403 specifically
                if e.response.status_code == 403:
                    error_msg = (
                        "Access denied (403 Forbidden).\n\n"
                        "This usually means:\n"
                        "1. Token is invalid or expired\n"
                        "2. User doesn't have vault access\n"
                        "3. Server requires vault-specific authentication\n\n"
                        "Try clicking 'Test Connection' again to get a fresh token."
                    )
            except:
                pass
            
            self.write({
                'connection_message': _(
                    "❌ Failed to Get Vaults\n\n"
                    "HTTP Status: %s\n"
                    "Error: %s"
                ) % (status_code, error_msg),
                'vault_list': False,
            })
            raise ValidationError(_("Failed to get vaults: %s") % error_msg)
            
        except Exception as e:
            _logger.exception("=== Get Vaults Unexpected Error ===")
            self.write({
                'connection_message': _("❌ Unexpected Error: %s") % str(e),
                'vault_list': False,
            })
            raise ValidationError(_("Unexpected error: %s") % str(e))

    def action_clear_token(self):
        """Clear token and vault data"""
        self.write({
            'auth_token': False,
            'token_expiry': False,
            'is_connected': False,
            'vault_list': False,
            'connection_message': False,
        })
        
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Cleared'),
                'message': _('Token and vault data cleared.'),
                'type': 'info',
            }
        }

    @api.model
    def get_user_config(self):
        """Get current user's M-Files configuration"""
        config = self.search([
            ('user_id', '=', self.env.user.id),
            ('company_id', '=', self.env.company.id)
        ], limit=1)
        
        if not config:
            return False
        
        return {
            'id': config.id,
            'server_url': config.server_url,
            'is_connected': config.is_connected,
            'auth_token': config.auth_token,
        }
    

    def get_vault_token(self, vault_guid):
        """
        Get vault-specific authentication token
        
        Args:
            vault_guid: Vault GUID with braces, e.g. {ABC-123...}
        
        Returns:
            str: Vault-specific authentication token
        """
        self.ensure_one()
        
        if not vault_guid.startswith('{'):
            vault_guid = f"{{{vault_guid}}}"
        
        server_url = self._normalize_url(self.server_url)
        auth_url = f"{server_url}/server/authenticationtokens"
        
        auth_payload = {
            "Username": self.username,
            "Password": self.password,
            "VaultGuid": vault_guid,
        }
        
        if self.auth_type == 'windows':
            auth_payload["WindowsUser"] = True
        
        _logger.info(f"=== Getting Vault-Specific Token ===")
        _logger.info(f"Vault: {vault_guid}")
        
        try:
            response = requests.post(
                auth_url,
                json=auth_payload,
                headers={'Content-Type': 'application/json'},
                timeout=10,
                verify=False
            )
            
            _logger.info(f"Response Status: {response.status_code}")
            response.raise_for_status()
            
            auth_data = response.json()
            token = auth_data.get('Value')
            
            if not token:
                raise ValidationError(_("No token received for vault"))
            
            _logger.info(f"✓ Vault token received")
            return token
            
        except requests.exceptions.HTTPError as e:
            _logger.error(f"HTTP Error: {e}")
            _logger.error(f"Response: {e.response.text if e.response else 'N/A'}")
            raise ValidationError(_(
                "Failed to get vault token.\n\n"
                "Vault: %s\n"
                "Error: %s"
            ) % (vault_guid, str(e)))
            
        except Exception as e:
            _logger.exception("Unexpected error getting vault token")
            raise ValidationError(_("Error: %s") % str(e))

    def get_object_types(self, vault_guid):
        """Get all object types in a vault"""
        self.ensure_one()
        
        if not vault_guid.startswith('{'):
            vault_guid = f"{{{vault_guid}}}"
        
        # Get token from vault list or fetch fresh
        import json
        vault_token = None
        
        if self.vault_list:
            try:
                vaults = json.loads(self.vault_list)
                for vault in vaults:
                    if vault.get('GUID') == vault_guid:
                        vault_token = vault.get('Authentication')
                        _logger.info(f"Using token from vault list")
                        break
            except:
                pass
        
        if not vault_token:
            vault_token = self.get_vault_token(vault_guid)
        
        server_url = self._normalize_url(self.server_url)
        vault_guid_clean = vault_guid.strip('{}')
        
        # Correct endpoint for this M-Files version
        url = f"{server_url}/structure/objecttypes?vault={vault_guid_clean}"
        
        _logger.info(f"=== Fetching Object Types ===")
        _logger.info(f"URL: {url}")
        
        try:
            response = requests.get(
                url,
                headers={'X-Authentication': vault_token},
                timeout=10,
                verify=False
            )
            
            _logger.info(f"Response Status: {response.status_code}")
            response.raise_for_status()
            
            object_types = response.json()
            
            # Filter to only real object types
            real_types = [
                ot for ot in object_types 
                if ot.get('RealObjectType', True) and ot.get('AllowAdding', True)
            ]
            
            _logger.info(f"✓ Found {len(real_types)} object types")
            return real_types
            
        except requests.exceptions.HTTPError as e:
            _logger.error(f"HTTP Error: {e}")
            raise ValidationError(_("Failed to get object types.\n\nError: %s") % str(e))
            
        except Exception as e:
            _logger.exception("Unexpected error getting object types")
            raise ValidationError(_("Error: %s") % str(e))

    def get_classes(self, vault_guid, object_type_id):
        """Get all classes for an object type"""
        self.ensure_one()
        
        if not vault_guid.startswith('{'):
            vault_guid = f"{{{vault_guid}}}"
        
        # Get token
        import json
        vault_token = None
        if self.vault_list:
            try:
                vaults = json.loads(self.vault_list)
                for vault in vaults:
                    if vault.get('GUID') == vault_guid:
                        vault_token = vault.get('Authentication')
                        break
            except:
                pass
        
        if not vault_token:
            vault_token = self.get_vault_token(vault_guid)
        
        server_url = self._normalize_url(self.server_url)
        vault_guid_clean = vault_guid.strip('{}')
        
        # Correct endpoint
        url = f"{server_url}/structure/classes?vault={vault_guid_clean}&objtype={object_type_id}"
        
        _logger.info(f"=== Fetching Classes ===")
        _logger.info(f"URL: {url}")
        
        try:
            response = requests.get(
                url,
                headers={'X-Authentication': vault_token},
                timeout=10,
                verify=False
            )
            
            _logger.info(f"Response Status: {response.status_code}")
            response.raise_for_status()
            
            classes = response.json()
            _logger.info(f"✓ Found {len(classes)} classes")
            return classes
            
        except requests.exceptions.HTTPError as e:
            _logger.error(f"HTTP Error: {e}")
            raise ValidationError(_("Failed to get classes.\n\nError: %s") % str(e))
            
        except Exception as e:
            _logger.exception("Unexpected error getting classes")
            raise ValidationError(_("Error: %s") % str(e))

    def get_property_definitions(self, vault_guid):
        """Get all property definitions for a vault"""
        self.ensure_one()
        
        try:
            # Try to use token from vault_list first
            vault_token = None
            if self.vault_list:
                import json
                vaults = json.loads(self.vault_list)
                for vault in vaults:
                    if vault['GUID'] == vault_guid:
                        vault_token = vault.get('Authentication')
                        _logger.info("Using token from vault list")
                        break
            
            # Fall back to getting a new token
            if not vault_token:
                vault_token = self.get_vault_token(vault_guid)
            
            # Normalize vault GUID (remove braces for URL)
            vault_guid_clean = vault_guid.strip('{}')
            
            server_url = self._normalize_url(self.server_url)
            
            # CORRECTED ENDPOINT: /structure/properties (not propertydefinitions)
            url = f"{server_url}/structure/properties?vault={vault_guid_clean}"
            
            _logger.info("=== Fetching Property Definitions ===")
            _logger.info(f"URL: {url}")
            
            response = requests.get(
                url,
                headers={'X-Authentication': vault_token},
                timeout=30,
                verify=False
            )
            
            _logger.info(f"Response Status: {response.status_code}")
            
            response.raise_for_status()
            properties = response.json()
            
            _logger.info(f"✓ Found {len(properties)} property definitions")
            
            return properties
            
        except requests.exceptions.HTTPError as e:
            _logger.error(f"HTTP Error: {e}")
            raise ValidationError(_("Failed to get property definitions.\n\nError: %s") % str(e))
        except Exception as e:
            _logger.exception("Failed to get property definitions")
            raise ValidationError(_("Failed to get property definitions.\n\nError: %s") % str(e))

    def get_value_list_items(self, vault_guid, valuelist_id):
        """Get items from a value list"""
        self.ensure_one()
        
        if not vault_guid.startswith('{'):
            vault_guid = f"{{{vault_guid}}}"
        
        # Get token
        import json
        vault_token = None
        if self.vault_list:
            try:
                vaults = json.loads(self.vault_list)
                for vault in vaults:
                    if vault.get('GUID') == vault_guid:
                        vault_token = vault.get('Authentication')
                        break
            except:
                pass
        
        if not vault_token:
            vault_token = self.get_vault_token(vault_guid)
        
        server_url = self._normalize_url(self.server_url)
        vault_guid_clean = vault_guid.strip('{}')
        
        # Correct endpoint
        url = f"{server_url}/structure/valuelists/{valuelist_id}/items?vault={vault_guid_clean}"
        
        _logger.info(f"=== Fetching Value List Items ===")
        _logger.info(f"URL: {url}")
        
        try:
            response = requests.get(
                url,
                headers={'X-Authentication': vault_token},
                timeout=10,
                verify=False
            )
            
            _logger.info(f"Response Status: {response.status_code}")
            response.raise_for_status()
            
            items = response.json()
            _logger.info(f"✓ Found {len(items)} items")
            return items
            
        except requests.exceptions.HTTPError as e:
            _logger.error(f"HTTP Error: {e}")
            raise ValidationError(_("Failed to get value list items.\n\nError: %s") % str(e))
            
        except Exception as e:
            _logger.exception("Unexpected error getting value list items")
            raise ValidationError(_("Error: %s") % str(e))
        


    def action_test_metadata(self):
        """Test metadata fetching - can be called from a button"""
        self.ensure_one()
        
        if not self.vault_list:
            raise ValidationError(_("Please get vaults first (click 'Get Vaults' button)"))
        
        try:
            import json
            vaults = json.loads(self.vault_list)
            
            if not vaults:
                raise ValidationError(_("No vaults available"))
            
            # Use first vault for testing
            test_vault = vaults[0]
            vault_guid = test_vault['GUID']
            vault_name = test_vault['Name']
            
            _logger.info(f"Testing metadata with vault: {vault_name}")
            
            # Test 1: Get object types
            object_types = self.get_object_types(vault_guid)
            
            if not object_types:
                raise ValidationError(_("No object types found in vault"))
            
            # Test 2: Get classes for first object type
            test_objtype = object_types[0]
            classes = self.get_classes(vault_guid, test_objtype['ID'])
            
            # Test 3: Get ALL properties for vault
            properties = self.get_property_definitions(vault_guid)
            
            # Build result message
            result_msg = _(
                "✅ Metadata Test Successful!\n\n"
                "Vault: %s\n"
                "Object Types: %d\n"
                "Classes: %d\n"
                "Properties: %d\n\n"
                "Sample Object Type: %s\n"
                "Sample Class: %s"
            ) % (
                vault_name,
                len(object_types),
                len(classes),
                len(properties),
                object_types[0].get('Name', 'Unknown'),
                classes[0].get('Name', 'Unknown') if classes else 'N/A'
            )
            
            self.write({
                'connection_message': result_msg
            })
            
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('✅ Metadata Test Successful!'),
                    'message': _(
                        'Found:\n'
                        '- %d Object Types\n'
                        '- %d Classes\n'
                        '- %d Properties'
                    ) % (len(object_types), len(classes), len(properties)),
                    'type': 'success',
                }
            }
            
        except Exception as e:
            _logger.exception("Metadata test failed")
            raise ValidationError(_("Metadata test failed:\n\n%s") % str(e))

    def action_test_property_endpoints(self):
        """Test different property endpoint patterns"""
        self.ensure_one()
        
        if not self.vault_list:
            raise ValidationError(_("Please get vaults first"))
        
        try:
            import json
            vaults = json.loads(self.vault_list)
            test_vault = vaults[0]
            vault_guid = test_vault['GUID']
            vault_guid_clean = vault_guid.strip('{}')
            vault_token = test_vault.get('Authentication')
            
            server_url = self._normalize_url(self.server_url)
            
            # Get object types and classes first
            object_types = self.get_object_types(vault_guid)
            test_objtype = object_types[0]
            classes = self.get_classes(vault_guid, test_objtype['ID'])
            
            if not classes:
                raise ValidationError(_("No classes found"))
            
            test_class = classes[0]
            
            # Test different property endpoint patterns
            endpoints_to_test = [
                # Try without vault parameter
                f"/structure/propertydefinitions",
                
                # Try with class ID
                f"/structure/classes/{test_class['ID']}/propertydefinitions",
                f"/structure/classes/{test_class['ID']}/propertydefinitions?vault={vault_guid_clean}",
                
                # Try different formats
                f"/structure/properties",
                f"/structure/properties?vault={vault_guid_clean}",
            ]
            
            results = []
            _logger.info(f"=== Testing Property Endpoints ===")
            _logger.info(f"Class: {test_class['Name']} (ID: {test_class['ID']})")
            
            for endpoint in endpoints_to_test:
                url = f"{server_url}{endpoint}"
                _logger.info(f"Testing: {url}")
                
                try:
                    response = requests.get(
                        url,
                        headers={'X-Authentication': vault_token},
                        timeout=10,
                        verify=False
                    )
                    
                    status = response.status_code
                    _logger.info(f"  Status: {status}")
                    
                    if status == 200:
                        try:
                            data = response.json()
                            results.append(f"✅ {endpoint} - SUCCESS ({len(data)} items)")
                            _logger.info(f"  ✅ SUCCESS! Found {len(data)} properties")
                            _logger.info(f"  Sample: {data[0] if data else 'empty'}")
                        except:
                            results.append(f"✅ {endpoint} - SUCCESS (non-JSON)")
                    else:
                        results.append(f"❌ {endpoint} - {status}")
                        
                except Exception as e:
                    results.append(f"❌ {endpoint} - Error")
                    _logger.error(f"  Error: {str(e)[:100]}")
            
            result_msg = f"Property Endpoint Test:\n\n" + "\n".join(results)
            
            self.write({'connection_message': result_msg})
            
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Test Complete'),
                    'message': _('Check connection status'),
                    'type': 'info',
                    'sticky': True,
                }
            }
            
        except Exception as e:
            _logger.exception("Test failed")
            raise ValidationError(_("Test failed:\n\n%s") % str(e))


    def action_test_class_details(self):
        """Test getting detailed class information with properties"""
        self.ensure_one()
        
        if not self.vault_list:
            raise ValidationError(_("Please get vaults first"))
        
        try:
            import json
            vaults = json.loads(self.vault_list)
            test_vault = vaults[0]
            vault_guid = test_vault['GUID']
            vault_guid_clean = vault_guid.strip('{}')
            vault_token = test_vault.get('Authentication')
            
            server_url = self._normalize_url(self.server_url)
            
            # Get classes first
            classes = self.get_classes(vault_guid, 0)  # Document type
            test_class = classes[0]
            
            # Test different class detail endpoints
            endpoints = [
                f"/structure/classes/{test_class['ID']}?vault={vault_guid_clean}",
                f"/structure/classes/{test_class['ID']}/properties?vault={vault_guid_clean}",
                f"/structure/objecttypes/0/classes/{test_class['ID']}?vault={vault_guid_clean}",
            ]
            
            results = []
            _logger.info(f"=== Testing Class Detail Endpoints ===")
            _logger.info(f"Class: {test_class['Name']} (ID: {test_class['ID']})")
            
            for endpoint in endpoints:
                url = f"{server_url}{endpoint}"
                _logger.info(f"\nTesting: {url}")
                
                try:
                    response = requests.get(
                        url,
                        headers={'X-Authentication': vault_token},
                        timeout=10,
                        verify=False
                    )
                    
                    status = response.status_code
                    _logger.info(f"  Status: {status}")
                    
                    if status == 200:
                        data = response.json()
                        _logger.info(f"  ✅ SUCCESS!")
                        _logger.info(f"  Response keys: {list(data.keys()) if isinstance(data, dict) else 'is a list'}")
                        _logger.info(f"  Full response: {json.dumps(data, indent=2)[:1000]}")
                        
                        # Check for property information
                        if isinstance(data, dict):
                            if 'AssociatedPropertyDefs' in data:
                                results.append(f"✅ {endpoint}\n   Has AssociatedPropertyDefs: {len(data['AssociatedPropertyDefs'])} properties")
                            elif 'Properties' in data:
                                results.append(f"✅ {endpoint}\n   Has Properties: {len(data['Properties'])} properties")
                            else:
                                results.append(f"✅ {endpoint}\n   Keys: {', '.join(data.keys())}")
                        else:
                            results.append(f"✅ {endpoint}\n   Returned list with {len(data)} items")
                    else:
                        results.append(f"❌ {endpoint} - {status}")
                        
                except Exception as e:
                    results.append(f"❌ {endpoint} - Error: {str(e)[:50]}")
                    _logger.error(f"  Error: {str(e)}")
            
            result_msg = f"Class Detail Test:\n\n" + "\n\n".join(results)
            self.write({'connection_message': result_msg})
            
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Class Details Test'),
                    'message': _('Check connection status for results'),
                    'type': 'info',
                    'sticky': True,
                }
            }
            
        except Exception as e:
            _logger.exception("Test failed")
            raise ValidationError(_("Test failed:\n\n%s") % str(e))


    def get_class_details(self, vault_guid, class_id):
        """Get detailed information about a class including its associated properties"""
        self.ensure_one()
        
        try:
            # Get vault token
            vault_token = None
            if self.vault_list:
                import json
                vaults = json.loads(self.vault_list)
                for vault in vaults:
                    if vault['GUID'] == vault_guid:
                        vault_token = vault.get('Authentication')
                        _logger.info("Using token from vault list")
                        break
            
            if not vault_token:
                vault_token = self.get_vault_token(vault_guid)
            
            vault_guid_clean = vault_guid.strip('{}')
            server_url = self._normalize_url(self.server_url)
            
            url = f"{server_url}/structure/classes/{class_id}?vault={vault_guid_clean}"
            
            _logger.info("=== Fetching Class Details ===")
            _logger.info(f"URL: {url}")
            
            response = requests.get(
                url,
                headers={'X-Authentication': vault_token},
                timeout=30,
                verify=False
            )
            
            _logger.info(f"Response Status: {response.status_code}")
            response.raise_for_status()
            
            class_details = response.json()
            
            _logger.info(f"✓ Class: {class_details.get('Name')}")
            _logger.info(f"✓ Associated Properties: {len(class_details.get('AssociatedPropertyDefs', []))}")
            
            return class_details
            
        except requests.exceptions.HTTPError as e:
            _logger.error(f"HTTP Error: {e}")
            raise ValidationError(_("Failed to get class details.\n\nError: %s") % str(e))
        except Exception as e:
            _logger.exception("Failed to get class details")
            raise ValidationError(_("Failed to get class details.\n\nError: %s") % str(e))

    def action_test_endpoints(self):
        """Test which M-Files REST endpoints are available"""
        self.ensure_one()
        
        if not self.vault_list:
            raise ValidationError(_("Please get vaults first"))
        
        try:
            import json
            vaults = json.loads(self.vault_list)
            test_vault = vaults[0]
            vault_guid = test_vault['GUID']
            vault_guid_clean = vault_guid.strip('{}')
            
            # Use the Authentication token that came with the vault list
            vault_token = test_vault.get('Authentication')
            
            if not vault_token:
                # Fall back to getting a fresh token
                vault_token = self.get_vault_token(vault_guid)
            
            server_url = self._normalize_url(self.server_url)
            
            # Test different endpoint patterns
            endpoints_to_test = [
                # Modern format
                f"/server/vaults/{vault_guid_clean}/structure/objecttypes",
                f"/server/vaults/{vault_guid}/structure/objecttypes",
                
                # Alternative formats
                f"/structure/objecttypes?vault={vault_guid_clean}",
                f"/vaults/{vault_guid_clean}/objecttypes",
                
                # Root structure
                f"/structure/objecttypes",
                
                # Old format with .aspx
                f"/server/vaults/{vault_guid_clean}/structure/objecttypes.aspx",
            ]
            
            results = []
            _logger.info(f"=== Testing Endpoints for Vault: {test_vault['Name']} ===")
            
            for endpoint in endpoints_to_test:
                url = f"{server_url}{endpoint}"
                _logger.info(f"Testing: {url}")
                
                try:
                    response = requests.get(
                        url,
                        headers={'X-Authentication': vault_token},
                        timeout=10,
                        verify=False
                    )
                    
                    status = response.status_code
                    _logger.info(f"  Status: {status}")
                    
                    if status == 200:
                        try:
                            data = response.json()
                            results.append(f"✅ {endpoint} - SUCCESS ({len(data)} items)")
                            _logger.info(f"  ✅ SUCCESS! Response: {data[:200]}")
                        except:
                            results.append(f"✅ {endpoint} - SUCCESS (non-JSON)")
                    else:
                        results.append(f"❌ {endpoint} - {status}")
                        
                except Exception as e:
                    results.append(f"❌ {endpoint} - Error: {str(e)[:50]}")
                    _logger.error(f"  Error: {str(e)}")
            
            result_msg = "Endpoint Test Results:\n\n" + "\n".join(results)
            
            self.write({
                'connection_message': result_msg
            })
            
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Endpoint Test Complete'),
                    'message': _('Check connection status for results'),
                    'type': 'info',
                    'sticky': True,
                }
            }
            
        except Exception as e:
            _logger.exception("Endpoint test failed")
            raise ValidationError(_("Test failed:\n\n%s") % str(e))