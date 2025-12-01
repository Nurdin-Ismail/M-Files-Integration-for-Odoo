# M-Files Integration for Odoo

## What This Does

This is a custom Odoo module that connects Odoo with M-Files document management system. It allows users to save file attachments from Odoo directly to M-Files with proper metadata and classification.

**Current Status:** Backend integration complete and tested. Frontend UI in development.

---

## What's Been Built

### Backend API Integration (Complete)

**Authentication & Connection**
- ✅ Full M-Files REST API authentication (Windows AD and M-Files native)
- ✅ Per-user configuration management
- ✅ Automatic token handling with expiration management
- ✅ Connection testing and validation
- ✅ URL normalization for different M-Files server setups

**Vault Management**
- ✅ Vault discovery and enumeration
- ✅ Vault-specific token generation
- ✅ Multi-vault support per user

**Metadata Retrieval**
- ✅ Object type fetching with filtering
- ✅ Class enumeration for each object type
- ✅ Property definition retrieval
- ✅ Value list item loading for dropdowns
- ✅ Class detail fetching with associated properties

**Infrastructure**
- ✅ Comprehensive error handling and logging
- ✅ Response parsing and validation
- ✅ Metadata caching
- ✅ Request timeout handling

### Frontend Components (In Progress)

**User Interface**
- ✅ Cloud icon integration on binary/attachment fields
- ✅ Click event handling
- ✅ BinaryField component patching
- 🚧 Modal system for vault/class selection
- 🚧 Dynamic metadata form generation
- 🚧 File upload workflow

---

## Technical Architecture

### Backend Models

**mfiles.user.config**
```python
# Core configuration model
- server_url: M-Files server endpoint
- auth_type: Windows or M-Files authentication
- username/password: User credentials
- auth_token: Current authentication token
- token_expiry: Token expiration timestamp
- vault_list: Cached vault information
- is_connected: Connection status
```

**Key Methods Implemented:**
```python
action_test_connection()           # Authenticate and obtain token
action_get_vaults()                # Retrieve available vaults
get_vault_token(vault_guid)        # Get vault-specific auth
get_object_types(vault_guid)       # Fetch document types
get_classes(vault_guid, ot_id)     # Get classes for object type
get_property_definitions(vault)    # Retrieve property metadata
get_value_list_items(vault, vl_id) # Load dropdown values
get_class_details(vault, class_id) # Get class with properties
```

### Frontend Implementation

**JavaScript (Owl Framework)**
```javascript
// BinaryField patch for M-Files integration
patch(BinaryField.prototype, {
    async onMFilesSave(ev) {
        // Captures file info and triggers M-Files workflow
        // Record context, file name, and model data captured
    }
});
```

**XML Templates**
```xml
<!-- Cloud icon added to file attachments -->
<button class="btn btn-link btn-sm fa fa-cloud"
        data-tooltip="Save to M-Files"
        t-on-click="onMFilesSave">
</button>
```

---

## M-Files API Integration

### Endpoints Implemented
```
Base: /REST/server/

Authentication:
  POST /authenticationtokens

Vault Operations:
  GET /vaults

Structure/Metadata:
  GET /structure/objecttypes?vault={guid}
  GET /structure/classes?vault={guid}&objtype={id}
  GET /structure/properties?vault={guid}
  GET /structure/valuelists/{id}/items?vault={guid}
  GET /structure/classes/{id}?vault={guid}
```

### Authentication Flow
```
User Configuration → Test Connection → Token Received
→ Get Vaults → Vault List + Vault Tokens
→ Metadata Operations Available
```

### Security Implementation
- User credentials isolated per company
- Token-based authentication with auto-refresh
- Vault-specific tokens for enhanced security
- No password logging or exposure
- Per-user access control

---

## Installation & Setup

### Requirements
- Odoo 15.0+
- M-Files Server with REST API enabled
- Network connectivity to M-Files server
- Valid user credentials (Windows domain or M-Files account)

### Configuration Steps
1. Install module in Odoo
2. Navigate to user menu → M-Files Configuration
3. Enter M-Files server URL: `http://your-server/REST/`
4. Select authentication type
5. Enter credentials (format: `DOMAIN\username` for Windows)
6. Click "Test Connection" - verify success
7. Click "Get Vaults" - see available vaults
8. Use "Test Metadata" to verify API connectivity

---

## Testing & Validation

**Available Test Functions:**
```python
action_test_connection()     # Test authentication
action_test_metadata()       # Verify metadata retrieval
action_test_endpoints()      # Validate API endpoints
action_test_class_details()  # Test class information
```

All backend functionality has been tested against live M-Files installations with various authentication configurations and vault structures.

---

## Use Cases

This integration supports:
- **Accounting**: Invoice and receipt archival with accounting metadata
- **Sales**: Contract and quotation management with customer classification
- **HR**: Employee document storage with confidentiality controls
- **Legal**: Contract management with version tracking
- **Operations**: Quality documentation and procedure management



## End Goal

Complete integration allowing users to click a cloud icon on any Odoo attachment, select a vault and document class through an intuitive modal interface, fill in required metadata fields dynamically generated from M-Files property definitions, and upload the file directly to M-Files with full metadata - all without leaving Odoo.

---

## About

**Status:** Backend Complete, UI Development Phase  
**Type:** Enterprise Third-Party Integration

The backend integration is production-ready and handles all M-Files API communication reliably. The remaining work involves building the user-facing modal workflow for vault selection, class selection, and metadata input.

---

