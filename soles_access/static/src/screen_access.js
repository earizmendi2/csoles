/** @odoo-module **/

import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { STATIC_ACTIONS_GROUP_NUMBER } from "@web/search/action_menus/action_menus";
import { FormController } from "@web/views/form/form_controller";
import { ListController } from "@web/views/list/list_controller";
import { Component } from "@odoo/owl";

const CONFIG_KEY = "SolesAccessConfig";

// El servidor marca la vista con lo que el rol no permite.
const flag = (env, name) => env.config?.viewArch?.getAttribute?.(name) === "1";

// Un objeto por controlador: «super» queda ligado al objeto que se aplica.
const makeControllerPatch = () => ({
    getStaticActionMenuItems() {
        const items = super.getStaticActionMenuItems();
        if (flag(this.env, "soles_no_export")) {
            delete items.export;
        }
        if (flag(this.env, "soles_no_archive")) {
            delete items.archive;
            delete items.unarchive;
        }
        if (flag(this.env, "soles_readonly")) {
            delete items.addPropertyFieldValue;
        }
        return items;
    },
    get actionMenuItems() {
        return flag(this.env, "soles_no_cog") ? { action: [], print: [] } : super.actionMenuItems;
    },
});
patch(ListController.prototype, makeControllerPatch());
patch(FormController.prototype, makeControllerPatch());

patch(CogMenu.prototype, {
    async _registryItems() {
        const items = await super._registryItems();
        if (flag(this.env, "soles_no_cog")) {
            return items.filter((item) => item.key === CONFIG_KEY);
        }
        if (flag(this.env, "soles_no_export")) {
            // Insertar en hoja de cálculo también saca los datos.
            return items.filter((item) => !/spreadsheet/i.test(item.key));
        }
        return items;
    },
});

export class SolesAccessConfig extends Component {
    static template = "soles_access.ConfigItem";
    static components = { DropdownItem };
    static props = {};

    async open() {
        // El menú se cierra al elegir: useService cancelaría la petición con él.
        const { orm, action } = this.env.services;
        const model = this.env.searchModel.resModel;
        action.doAction(await orm.call("soles.access.screen", "action_open_config", [model]));
    }
}

registry.category("cogMenu").add(
    "soles-access-config",
    {
        Component: SolesAccessConfig,
        groupNumber: STATIC_ACTIONS_GROUP_NUMBER,
        isDisplayed: async ({ config, searchModel }) =>
            config.actionType === "ir.actions.act_window" &&
            ["form", "list", "kanban"].includes(config.viewType) &&
            !searchModel?.resModel?.startsWith("soles.access.") &&
            (await user.hasGroup("soles_access.group_access_manager")),
    },
    { sequence: 200 }
);
