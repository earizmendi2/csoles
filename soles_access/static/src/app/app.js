/** @odoo-module **/

import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";
import { Component, onMounted, onWillUnmount, useState } from "@odoo/owl";
import { ExceptionsPage } from "./exceptions";
import { GroupsPage } from "./groups";
import { RolesPage } from "./roles";
import { UsersPage } from "./users";

const PAGES = { roles: RolesPage, users: UsersPage, exceptions: ExceptionsPage, groups: GroupsPage };

export class SolesAccessApp extends Component {
    static template = "soles_access.App";
    static props = { ...standardActionServiceProps };

    setup() {
        const orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.params = this.props.action.params || {};
        this.state = useState({ tab: this.params.tab in PAGES ? this.params.tab : "roles", extra: {} });
        this.dirty = false;
        // Lo que comparten las páginas.
        this.app = {
            call: (method, ...args) => orm.call("soles.access.app", method, args),
            ok: (message) => this.notification.add(message, { type: "success" }),
            go: (tab, extra = {}) => this.go(tab, extra),
            setDirty: (dirty) => (this.dirty = dirty),
            confirm: (body, label, title = "Accesos Soles") => this.confirm(body, label, title),
            leave: () => this.leave(),
        };
        useSetupAction({ beforeLeave: () => this.leave() });
        onMounted(() => this.paint());
        onWillUnmount(() => {
            document.body.classList.remove("o_soles_app");
            delete document.body.dataset.solesTab;
        });
    }

    paint() {
        document.body.classList.add("o_soles_app");
        document.body.dataset.solesTab = this.state.tab;
    }

    get Page() {
        return PAGES[this.state.tab];
    }

    confirm(body, confirmLabel, title) {
        return new Promise((resolve) => {
            this.dialog.add(
                ConfirmationDialog,
                { title, body, confirmLabel, cancelLabel: "Cancelar",
                  confirm: () => resolve(true), cancel: () => resolve(false) },
                { onClose: () => resolve(false) }
            );
        });
    }

    async leave() {
        if (!this.dirty) {
            return true;
        }
        const ok = await this.confirm("Hay cambios sin guardar. ¿Salir sin guardarlos?", "Salir sin guardar");
        if (ok) {
            this.dirty = false;
        }
        return ok;
    }

    async go(tab, extra) {
        if (await this.leave()) {
            Object.assign(this.state, { tab, extra });
            this.paint();
        }
    }
}

registry.category("actions").add("soles_access.app", SolesAccessApp);
