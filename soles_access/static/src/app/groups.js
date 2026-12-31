/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";

export class GroupsPage extends Component {
    static template = "soles_access.Groups";
    static props = { app: Object, params: Object };

    setup() {
        this.app = this.props.app;
        this.state = useState({
            custom: true, text: "", total: 0, groups: [], group: null, access: {}, out: new Set(),
            page: "access", busy: false, limit: 40,
        });
        onWillStart(async () => {
            await this.load();
            if (this.state.groups.length) {
                await this.open(this.state.groups[0].id);
            }
        });
    }

    async load() {
        Object.assign(this.state, await this.app.call("groups", this.state.custom, this.state.text));
    }

    async setCustom(custom) {
        this.state.custom = custom;
        await this.load();
    }

    onSearch(ev) {
        this.state.text = ev.target.value;
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.load(), 250);
    }

    async pick(id) {
        if (await this.app.leave()) {
            await this.open(id);
        }
    }

    async open(id) {
        const group = await this.app.call("group", id);
        this.state.out.clear();
        Object.assign(this.state, { group, access: {}, limit: 40 });
        this.app.setDirty(false);
    }

    isOn(access) {
        return access.id in this.state.access ? this.state.access[access.id] : access.active;
    }

    flipAccess(access) {
        const on = !this.isOn(access);
        if (on === access.active) {
            delete this.state.access[access.id];
        } else {
            this.state.access[access.id] = on;
        }
        this.app.setDirty(this.changes > 0);
    }

    flipUser(id) {
        const { out } = this.state;
        out.has(id) ? out.delete(id) : out.add(id);
        this.app.setDirty(this.changes > 0);
    }

    get changes() {
        return Object.keys(this.state.access).length + this.state.out.size;
    }

    async apply() {
        const { group, access, out } = this.state;
        if (!(await this.app.confirm(
            `Se aplicarán ${this.changes} cambio(s) a «${group.name}». Antes se guarda un respaldo.`, "Aplicar cambios"))) {
            return;
        }
        this.state.busy = true;
        try {
            await this.app.call("clean_group", group.id, access, [...out]);
            await this.load();
            await this.open(group.id);
            this.app.ok("Listo. Puedes regresarlo desde Historial › Respaldos de grupos.");
        } finally {
            this.state.busy = false;
        }
    }

    async archive() {
        const { group } = this.state;
        if (await this.app.confirm(`Se apagarán los accesos de «${group.name}». Se guarda un respaldo.`, "Archivar")) {
            await this.app.call("archive_group", group.id);
            this.state.group = null;
            this.app.setDirty(false);
            await this.load();
        }
    }
}
