/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { PivotRenderer } from "@web/views/pivot/pivot_renderer";

patch(PivotRenderer.prototype, {
    get solesCanExport() {
        return this.env.config?.viewArch?.getAttribute?.("soles_no_export") !== "1";
    },
});
