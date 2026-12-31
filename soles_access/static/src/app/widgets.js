/** @odoo-module **/

import { Component, onWillUnmount, useExternalListener, useRef, useState } from "@odoo/owl";

/** Buscador con lista: escribe, elige y avisa. */
export class Picker extends Component {
    static template = "soles_access.Picker";
    static props = {
        search: Function,
        onPick: Function,
        placeholder: { type: String, optional: true },
        label: { type: String, optional: true },
        value: { type: String, optional: true },
        keep: { type: Boolean, optional: true },
    };

    setup() {
        this.state = useState({ text: this.props.value || "", items: [], open: false, index: 0 });
        this.root = useRef("root");
        this.turn = 0;
        useExternalListener(window, "click", (ev) => {
            if (!this.root.el?.contains(ev.target)) {
                this.state.open = false;
            }
        });
        onWillUnmount(() => clearTimeout(this.timer));
    }

    onInput(ev) {
        this.state.text = ev.target.value;
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.load(this.state.text), 200);
    }

    async load(text) {
        const turn = ++this.turn;
        const items = await this.props.search(text);
        if (turn === this.turn) {
            Object.assign(this.state, { items, open: true, index: 0 });
        }
    }

    onKeydown(ev) {
        const { items, open, index } = this.state;
        if (!open || !items.length) {
            return;
        }
        if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
            ev.preventDefault();
            this.state.index = (index + (ev.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        } else if (ev.key === "Enter") {
            ev.preventDefault();
            this.pick(items[index]);
        } else if (ev.key === "Escape") {
            this.state.open = false;
        }
    }

    pick(item) {
        this.state.open = false;
        this.state.text = this.props.keep ? item.name : "";
        this.props.onPick(item);
    }
}

/** Permitir | Bloquear */
export class Mode extends Component {
    static template = "soles_access.Mode";
    static props = { value: Boolean, onChange: Function, deny: { type: String, optional: true }, label: String };
}
