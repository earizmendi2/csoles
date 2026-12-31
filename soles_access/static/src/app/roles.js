/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { Mode, Picker } from "./widgets";

export const OPS = [
    ["read", "Ver"],
    ["create", "Crear"],
    ["write", "Editar"],
    ["unlink", "Borrar"],
];
export const QUICK = [
    ["cog", "Engrane"],
    ["actions", "Acciones del engrane"],
    ["print", "Imprimir"],
    ["export", "Exportar"],
    ["import", "Importar"],
    ["archive", "Archivar"],
    ["duplicate", "Duplicar"],
];
export const SCOPES = [
    ["all", "Todos"],
    ["team", "Los de su equipo"],
    ["own", "Solo los suyos"],
];
export const KINDS = { button: "Botón", action: "Acción del engrane", report: "Imprimir" };
const LAST_ROLE = "soles_access.role";

const plain = (value) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const word = (allowed) => (allowed ? "allow" : "deny");

export class RolesPage extends Component {
    static template = "soles_access.Roles";
    static components = { Mode, Picker };
    static props = { app: Object, params: Object };

    setup() {
        this.app = this.props.app;
        Object.assign(this, { OPS, QUICK, SCOPES, KINDS });
        this.state = useState({
            roles: [], role: null, current: null, open: null, filter: "", element: "",
            only: false, method: "", busy: false, dirty: false, naming: null, advanced: false,
        });
        this.findScreens = async (text) =>
            (await this.app.call("find_screens", text)).map(([model, name]) => ({ name, detail: model, model }));
        this.findJobs = (text) => this.names("hr.job", text, this.state.role.jobs);
        this.findGroups = (text) => this.names("res.groups", text, this.state.role.groups);
        onWillStart(async () => {
            this.state.roles = await this.app.call("roles");
            let id = this.props.params.role_id;
            try {
                id = id || Number(localStorage.getItem(LAST_ROLE));
            } catch {
                id = id || 0;
            }
            const role = this.state.roles.find((r) => r.id === id) || this.state.roles.at(-1);
            await this.load(role.id, this.props.params.model);
        });
    }

    async names(model, text, selected) {
        const found = await this.app.call("search_names", model, text, selected.map((s) => s[0]));
        return found.map(([id, name]) => ({ id, name, detail: "" }));
    }

    // ------------------------------------------------------------ carga y guardado
    async load(id, model) {
        const role = await this.app.call("role", id);
        role.screens = role.screens.filter(Boolean);
        // Primero los que tiene. El orden no cambia mientras se edita, para no mover los botones.
        const order = { full: 0, part: 1, no: 2 };
        this.state.role = role;
        role.menus.forEach((m) => (m.rank = order[this.moduleState(m)]));
        Object.assign(this.state, { role, dirty: false, current: null });
        this.app.setDirty(false);
        try {
            localStorage.setItem(LAST_ROLE, id);
        } catch {
            // sin almacenamiento solo se pierde el último rol abierto
        }
        if (model) {
            await this.openScreen(model);
        } else if (role.screens.length) {
            this.state.current = role.screens[0].model;
        }
    }

    async onPickRole(ev) {
        const id = Number(ev.target.value);
        ev.target.value = this.state.role.id; // por si decide no salir
        if (id !== this.state.role.id && (await this.app.leave())) {
            this.state.open = null;
            await this.load(id);
        }
    }

    touch() {
        this.state.dirty = true;
        this.app.setDirty(true);
    }

    async save() {
        const role = this.state.role;
        const missing = role.screens.find((s) => ["own", "team"].includes(s.scope) && !s.owners.length);
        if (missing) {
            this.state.current = missing.model;
            return this.app.confirm(
                `En «${missing.name}» falta elegir qué dato dice de quién es el registro.`, "Entendido");
        }
        this.state.busy = true;
        try {
            await this.app.call("save_role", role.id, {
                name: role.name, description: role.description, parent_id: role.parent_id || false,
                quick: role.quick, modules: role.modules,
                jobs: role.jobs.map((j) => j[0]), groups: role.groups.map((g) => g[0]),
                screens: role.screens.map(({ model_id, ops, quick, scope, owners, lines }) => ({
                    model_id, ops, quick, scope, owners, lines })),
            });
            const model = this.state.current;
            this.state.roles = await this.app.call("roles");
            await this.load(role.id, model);
            this.app.ok(role.users
                ? `Guardado y aplicado a ${role.users} usuario(s). Deben recargar la página.`
                : "Guardado. Todavía nadie tiene este rol.");
        } finally {
            this.state.busy = false;
        }
    }

    async discard() {
        await this.load(this.state.role.id, this.state.current);
    }

    startNaming(copy) {
        const role = this.state.role;
        this.state.naming = { copy, name: copy ? `${role.name} (copia)` : "",
            parent: this.state.roles.find((r) => r.code === "basico").id };
    }

    async createRole() {
        const { copy, name, parent } = this.state.naming;
        if (!(await this.app.leave())) {
            return;
        }
        const id = await this.app.call("create_role", name, parent, copy ? this.state.role.id : false);
        this.state.naming = null;
        this.state.roles = await this.app.call("roles");
        await this.load(id);
    }

    async deleteRole() {
        const role = this.state.role;
        if (await this.app.confirm(`Se borrará el rol «${role.name}».`, "Borrar rol")) {
            await this.app.call("delete_role", role.id);
            this.state.roles = await this.app.call("roles");
            await this.load(this.state.roles[0].id);
        }
    }

    // ------------------------------------------------------------ módulos
    get menus() {
        const text = plain(this.state.filter);
        return this.state.role.menus
            .filter((m) => !text || plain(m.name).includes(text) ||
                m.children.some((c) => plain(c.name).includes(text)))
            .sort((a, b) => a.rank - b.rank);
    }

    moduleOn(menu) {
        const own = this.state.role.modules[menu.id];
        return own ? own === "allow" : menu.base;
    }

    isFull(menu) {
        const own = this.state.role.modules[menu.id];
        return own ? own === "allow" : menu.base_full;
    }

    /** completo | basico (lo que Odoo abre a cualquiera) | no */
    moduleState(menu) {
        return this.isFull(menu) ? "full" : this.moduleOn(menu) ? "part" : "no";
    }

    async setModule(menu, mode) {
        const same = mode === "allow" ? menu.base_full : mode === "deny" && !menu.base;
        this.state.role.modules[menu.id] = same ? "" : mode;
        this.touch();
        await this.refresh();
    }

    /** Lo que Odoo abre en cada pantalla, con los módulos como están ahora, sin guardar. */
    async refresh() {
        const role = this.state.role;
        const fresh = await this.app.call(
            "refresh_screens", role.id, role.modules, role.screens.map((s) => s.model));
        for (const screen of role.screens) {
            if (fresh[screen.model]) {
                screen.base_ops = fresh[screen.model].base_ops;
                screen.elements.forEach((e) => (e.reserved = fresh[screen.model].reserved.includes(e.id)));
            }
        }
    }

    menuOn(menu) {
        const own = this.state.role.modules[menu.id];
        return own ? own === "allow" : !menu.closed;
    }

    flipMenu(menu) {
        this.state.role.modules[menu.id] = this.menuOn(menu) ? "deny" : "";
        this.touch();
    }

    // ------------------------------------------------------------ pantallas
    get screen() {
        return this.state.role.screens.find((s) => s.model === this.state.current);
    }

    get changed() {
        return this.state.role.screens.filter((s) => this.countChanges(s) || s.model === this.state.current);
    }

    countChanges(screen) {
        return [screen.ops, screen.quick, screen.lines].reduce(
            (sum, values) => sum + Object.values(values).filter(Boolean).length, screen.scope ? 1 : 0);
    }

    summary(screen) {
        const can = OPS.filter(([op]) => this.opOn(screen, op)).map(([, name]) => name.toLowerCase());
        const off = screen.elements.filter((e) => !this.elementOn(screen, e)).length;
        return `Puede ${can.join(", ") || "nada"}. ${off} bloqueado(s)`;
    }

    async openScreen(model) {
        if (!this.state.role.screens.some((s) => s.model === model)) {
            this.state.role.screens.push(await this.app.call("screen", this.state.role.id, model));
            await this.refresh();
        }
        Object.assign(this.state, { current: model, element: "", only: false, method: "" });
        document.querySelector(".s-app")?.scrollTo({ top: 0, behavior: "smooth" });
    }

    resetScreen() {
        const screen = this.screen;
        for (const values of [screen.ops, screen.quick, screen.lines]) {
            for (const key in values) {
                values[key] = "";
            }
        }
        Object.assign(screen, { scope: "", owners: [] });
        this.touch();
    }

    opOn(screen, op) {
        return screen.ops[op] ? screen.ops[op] === "allow" : screen.base_ops[op];
    }

    setOp(op, on) {
        this.screen.ops[op] = on === this.screen.base_ops[op] ? "" : word(on);
    }

    flipOp(op) {
        const on = !this.opOn(this.screen, op);
        this.setOp(op, on);
        if (on && op !== "read" && !this.opOn(this.screen, "read")) {
            this.setOp("read", true);
        }
        if (!on && op === "read") {
            ["create", "write", "unlink"].forEach((other) => this.setOp(other, false));
        }
        this.touch();
    }

    /** Solo consulta: crear, editar y borrar quitados a propósito, aquí o en el rol base. */
    isReadonly(screen) {
        return ["create", "write", "unlink"].every((op) =>
            screen.ops[op] ? screen.ops[op] === "deny" : screen.explicit_ops[op] === false);
    }

    consultOnly() {
        const screen = this.screen;
        const now = this.isReadonly(screen);
        for (const op of ["create", "write", "unlink"]) {
            // Se guarda aunque coincida: así también se ocultan los botones de proceso.
            screen.ops[op] = now ? (screen.explicit_ops[op] === false ? "allow" : "") : "deny";
        }
        screen.ops.read = now ? "" : "allow";
        this.touch();
    }

    quickOn(cap) {
        const role = this.state.role;
        return role.quick[cap] ? role.quick[cap] === "allow" : role.base_quick[cap];
    }

    flipQuick(cap) {
        const on = !this.quickOn(cap);
        this.state.role.quick[cap] = on === this.state.role.base_quick[cap] && this.state.role.code !== "basico"
            ? "" : word(on);
        this.touch();
    }

    screenQuickBase(screen, cap) {
        return cap in screen.base_quick ? screen.base_quick[cap] : this.quickOn(cap);
    }

    screenQuickOn(screen, cap) {
        return screen.quick[cap] ? screen.quick[cap] === "allow" : this.screenQuickBase(screen, cap);
    }

    flipScreenQuick(cap) {
        const screen = this.screen;
        const on = !this.screenQuickOn(screen, cap);
        screen.quick[cap] = on === this.screenQuickBase(screen, cap) ? "" : word(on);
        this.touch();
    }

    scopeOf(screen) {
        return screen.scope || screen.base_scope || "all";
    }

    setScope(scope) {
        const screen = this.screen;
        screen.scope = scope;
        if (scope === "all") {
            screen.owners = [];
        } else if (!screen.owners.length) {
            screen.owners = [...screen.base_owners];
        }
        this.touch();
    }

    flipOwner(id) {
        const owners = this.screen.owners;
        this.screen.owners = owners.includes(id) ? owners.filter((o) => o !== id) : [...owners, id];
        this.touch();
    }

    // ------------------------------------------------------------ botones
    /** Cómo queda el botón si el rol no lo toca. */
    elementBase(screen, element) {
        if (element.base) {
            return element.base === "allow";
        }
        return !element.reserved &&
            !(this.isReadonly(screen) && element.kind !== "report" && !element.nav);
    }

    elementOn(screen, element) {
        const own = screen.lines[element.id];
        return own ? own === "allow" : this.elementBase(screen, element);
    }

    setElement(element, on) {
        const screen = this.screen;
        screen.lines[element.id] = on ? (this.elementBase(screen, element) ? "" : "allow") : "deny";
        this.touch();
    }

    get elements() {
        const screen = this.screen;
        const text = plain(this.state.element);
        return screen.elements.filter((e) =>
            (!text || plain(`${e.name} ${screen.model}.${e.technical}`).includes(text)) &&
            (!this.state.only || !this.elementOn(screen, e)));
    }

    blockedCount(screen) {
        return screen.elements.filter((e) => !this.elementOn(screen, e)).length;
    }

    async blockMethod() {
        const screen = this.screen;
        const element = await this.app.call("add_method", screen.model, this.state.method);
        if (!screen.elements.some((e) => e.id === element.id)) {
            screen.elements.push(element);
        }
        screen.lines[element.id] = "deny";
        Object.assign(this.state, { method: "", element: "" });
        this.touch();
    }

    // ------------------------------------------------------------ datos del rol
    setField(name, value) {
        this.state.role[name] = value;
        this.touch();
    }

    addTo(list, item) {
        this.state.role[list].push([item.id, item.name]);
        this.touch();
    }

    removeFrom(list, id) {
        this.state.role[list] = this.state.role[list].filter((i) => i[0] !== id);
        this.touch();
    }
}
