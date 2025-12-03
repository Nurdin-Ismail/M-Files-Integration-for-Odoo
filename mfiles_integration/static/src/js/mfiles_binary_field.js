/** @odoo-module **/

import { BinaryField } from "@web/views/fields/binary/binary_field";
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";

patch(BinaryField.prototype, {
    setup() {
        super.setup(...arguments);
        this.action = useService("action");
        this.notification = useService("notification");
    },

    async onMFilesSave(ev) {
        ev.preventDefault();
        ev.stopPropagation();

        // Get file data from the field
        const fileData = this.props.record.data[this.props.name];
        const fileName = this.fileName || "document.pdf";  // Use getter method, not this.state.fileName

        if (!fileData) {
            this.notification.add("No file to upload to M-Files", {
                type: "warning"
            });
            return;
        }

        // Open the wizard with file data pre-populated
        this.action.doAction({
            type: 'ir.actions.act_window',
            res_model: 'mfiles.upload.wizard',
            views: [[false, 'form']],
            target: 'new',
            context: {
                default_file_data: fileData,
                default_file_name: fileName,
            }
        });
    }
});