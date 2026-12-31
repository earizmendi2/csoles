/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { OPS, QUICK, SCOPES } from "./roles";
import { Mode, Picker } from "./widgets";

const EMPTY = {
    user_id: "", target: "element", model: "", model_name: "", model_id: false, element_id: "", method: "",
    operation: "create", quick: "export", scope: "all", owner_ids: [], menu_id: "", mode: "deny",
    reason: "", date_to: "",
};

export class ExceptionsPage extends Component {
    static template = "soles_access.Exceptions";
    static components = { Mode, Picker };
    static props = { app: Object, params: Object };

    setup() {
        this.app = this.props.app;
        Object.assign(this, { OPS, QUICK, SCOPES });
        this.targets = [
            ["element", "Un botón, acción o método"],
            ["operation", "Ver, crear, editar o borrar"],
            ["scope", "Qué registros ve"],
            ["quick", "Exportar, imprimir y otros"],
            ["module", "Un módulo completo"],
        ];
        this.state = useState({
            rows: [], ended: false, users: [], modules: [], elements: [], owners: [], busy: false, key: 0,
            form: { ...EMPTY, user_id: this.props.params.user_id || "" },
        });
        this.findScreens = async (text) =>
            (await this.app.call("find_screens", text)).map(([model, name]) => ({ name, detail: model, model }));
        this.findElements = async (text) => {
            const wanted = text.toLowerCase();
            return this.state.elements
                .map((e) => ({ id: e.id, name: e.name, detail: `${this.state.form.model}.${e.technical}` }))
                .filter((e) => `${e.name} ${e.detail}`.toLowerCase().includes(wanted));
        };
        onWillStart(async () => {
            const [options] = await Promise.all([this.app.call("exception_options"), this.load()]);
            Object.assign(this.state, options);
        });
    }

    async load() {
        this.state.rows = await this.app.call("exceptions", this.state.ended);
    }

    async setEnded(ended) {
        this.state.ended = ended;
        await this.load();
    }

    async pickScreen(item) {
        const options = await this.app.call("screen_options", item.model);
        Object.assign(this.state, { elements: options.elements, owners: options.owners });
        Object.assign(this.state.form, {
            model: item.model, model_name: item.name, model_id: options.model_id,
            element_id: "", method: "", owner_ids: [],
        });
    }

    flipOwner(id) {
        const owners = this.state.form.owner_ids;
        this.state.form.owner_ids = owners.includes(id) ? owners.filter((o) => o !== id) : [...owners, id];
    }

    async save() {
        const form = this.state.form;
        this.state.busy = true;
        try {
            const values = { user_id: Number(form.user_id), target: form.target, reason: form.reason,
                             date_to: form.date_to, mode: form.target === "scope" ? "allow" : form.mode };
            if (form.target === "module") {
                values.menu_id = Number(form.menu_id);
            } else {
                values.model_id = form.model_id;
            }
            if (form.target === "element") {
                values.element_id = form.element_id;
                if (!values.element_id && form.method) {
                    values.element_id = (await this.app.call("add_method", form.model, form.method)).id;
                }
            } else if (form.target === "scope") {
                Object.assign(values, { scope: form.scope, owner_ids: form.scope === "all" ? [] : form.owner_ids });
            } else if (form.target !== "module") {
                values[form.target] = form[form.target];
            }
            await this.app.call("add_exception", values);
            Object.assign(this.state, { form: { ...EMPTY }, elements: [], owners: [], ended: false, key: this.state.key + 1 });
            await this.load();
            this.app.ok("Excepción guardada. La persona debe recargar la página.");
        } finally {
            this.state.busy = false;
        }
    }

    async end(row) {
        if (await this.app.confirm(`${row.user} vuelve a tener solo lo de su rol en «${row.what}».`, "Terminar")) {
            await this.app.call("end_exception", row.id);
            await this.load();
        }
    }
}
