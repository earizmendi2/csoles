/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";

const plain = (value) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

export class UsersPage extends Component {
    static template = "soles_access.Users";
    static props = { app: Object, params: Object };

    setup() {
        this.app = this.props.app;
        const preset = this.props.params.users || [];
        this.state = useState({
            users: [], roles: [], text: "", job: "", withRole: "", role: this.props.params.role_id || "",
            picked: new Set(preset), only: preset.length > 0, busy: false,
        });
        onWillStart(() => this.load());
    }

    async load() {
        const [users, roles] = await Promise.all([this.app.call("users"), this.app.call("roles")]);
        Object.assign(this.state, { users, roles });
    }

    get jobs() {
        return [...new Set(this.state.users.map((u) => u.job).filter(Boolean))].sort((a, b) => a.localeCompare(b));
    }

    get shown() {
        const { text, job, withRole, only, picked } = this.state;
        const wanted = plain(text);
        return this.state.users.filter((u) =>
            (!wanted || plain(`${u.name} ${u.login}`).includes(wanted)) &&
            (!job || u.job === job) &&
            (!withRole || (withRole === "none" ? !u.role_id : String(u.role_id) === withRole)) &&
            (!only || picked.has(u.id)));
    }

    get allPicked() {
        return this.shown.length > 0 && this.shown.every((u) => this.state.picked.has(u.id));
    }

    flip(id) {
        const { picked } = this.state;
        picked.has(id) ? picked.delete(id) : picked.add(id);
    }

    flipAll() {
        const add = !this.allPicked;
        for (const user of this.shown) {
            add ? this.state.picked.add(user.id) : this.state.picked.delete(user.id);
        }
    }

    get chosen() {
        return this.state.users.filter((u) => this.state.picked.has(u.id));
    }

    async assign() {
        const people = this.chosen;
        const byJob = this.state.role === "job";
        const role = this.state.roles.find((r) => String(r.id) === String(this.state.role));
        const count = byJob ? people.filter((u) => u.suggested_id).length : people.length;
        const text = byJob
            ? `Se dará a ${count} de ${people.length} persona(s) el rol de su puesto. Los demás no tienen rol en su puesto.`
            : `Se asignará «${role.name}» a ${count} persona(s).`;
        if (!count || !(await this.app.confirm(
            `${text} Reemplaza sus permisos actuales y se guarda un respaldo de cada uno.`, "Asignar rol"))) {
            return;
        }
        this.state.busy = true;
        try {
            const done = await this.app.call("assign", people.map((u) => u.id), byJob ? false : role.id);
            this.state.picked.clear();
            this.state.only = false;
            await this.load();
            this.app.ok(`Rol asignado a ${done} persona(s). Deben recargar la página.`);
        } finally {
            this.state.busy = false;
        }
    }

    async release() {
        const people = this.chosen.filter((u) => u.role_id);
        if (people.length && (await this.app.confirm(
            `${people.length} persona(s) quedarán sin rol. Conservan los permisos que tienen hoy y se borran sus excepciones.`,
            "Quitar rol"))) {
            await this.app.call("release", people.map((u) => u.id));
            this.state.picked.clear();
            await this.load();
        }
    }
}
