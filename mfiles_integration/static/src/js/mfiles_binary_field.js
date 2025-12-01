/** @odoo-module **/

import { BinaryField } from "@web/views/fields/binary/binary_field";
import { patch } from "@web/core/utils/patch";

patch(BinaryField.prototype, {
    async onMFilesSave(ev) {
        ev.preventDefault();
        ev.stopPropagation();

        console.log("M-Files button clicked!");
        console.log("Record:", this.props.record);
        console.log("Field name:", this.props.name);
        console.log("File name:", this.fileName);

        // TODO: Open vault selection modal
        // For now, just log the data
        const { resModel, resId } = this.props.record;
        console.log("Model:", resModel, "ID:", resId);
    }
});