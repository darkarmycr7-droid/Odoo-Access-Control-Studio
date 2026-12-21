import { Component, proxy, useEffect, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const KINDS = [
    ["button", _t("Buttons")],
    ["smart", _t("Smart Buttons")],
    ["page", _t("Tabs")],
    ["link", _t("Links")],
    ["filter", _t("Search Filters")],
    ["groupby", _t("Group By")],
];

/**
 * Lists every button, smart button, tab, link, filter and group-by of the rule's model
 * (read from its views on the server) as ticks; the ticked keys are stored in a Json field.
 */
export class AcsElementPicker extends Component {
    static template = "access_control_studio.ElementPicker";
    props = useProps({ ...standardFieldProps });

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ model: null, elements: [], loading: false, error: "", search: "", onlyTicked: false });
        useEffect(() => {
            const model = this.props.record.data.model;
            if (model !== this.state.model) {
                this.load(model);
            }
        });
    }

    async load(model) {
        this.state.model = model;
        this.state.elements = [];
        this.state.error = "";
        if (!model) {
            return;
        }
        this.state.loading = true;
        try {
            const elements = await this.orm.call("acs.element.rule", "get_view_elements", [model]);
            for (const element of elements) {
                // button names that are action ids mean nothing to a reader
                element.showName = !/^\d+$/.test(element.name);
            }
            if (this.state.model === model) {
                this.state.elements = elements;
            }
        } catch (error) {
            this.state.error = error.data?.message || String(error);
        } finally {
            this.state.loading = false;
        }
    }

    get selected() {
        return new Set(this.props.record.data[this.props.name] || []);
    }

    get groups() {
        const selected = this.selected;
        const term = this.state.search.trim().toLowerCase();
        const known = new Set(this.state.elements.map((e) => e.key));
        const groups = [];
        for (const [kind, label] of KINDS) {
            const items = this.state.elements.filter(
                (e) =>
                    e.kind === kind &&
                    (!term || e.label.toLowerCase().includes(term) || e.name.toLowerCase().includes(term)) &&
                    (!this.state.onlyTicked || selected.has(e.key))
            );
            // elements ticked earlier that the views no longer contain
            const missing = [...selected]
                .filter((key) => key.startsWith(kind + ":") && !known.has(key))
                .map((key) => ({ key, kind, name: key.slice(kind.length + 1), label: key.slice(kind.length + 1), views: _t("not found in the current views") }));
            const all = [...items, ...missing];
            if (all.length) {
                groups.push({
                    kind,
                    label,
                    items: all,
                    count: all.filter((e) => selected.has(e.key)).length,
                });
            }
        }
        return groups;
    }

    isTicked(key) {
        return this.selected.has(key);
    }

    toggle(key) {
        if (this.props.readonly) {
            return;
        }
        const selected = this.selected;
        if (selected.has(key)) {
            selected.delete(key);
        } else {
            selected.add(key);
        }
        this.props.record.update({ [this.props.name]: [...selected] });
    }

    setGroup(group, value) {
        if (this.props.readonly) {
            return;
        }
        const selected = this.selected;
        for (const item of group.items) {
            if (value) {
                selected.add(item.key);
            } else {
                selected.delete(item.key);
            }
        }
        this.props.record.update({ [this.props.name]: [...selected] });
    }

    onSearch(ev) {
        this.state.search = ev.target.value;
    }

    toggleOnlyTicked() {
        this.state.onlyTicked = !this.state.onlyTicked;
    }
}

export const acsElementPicker = {
    component: AcsElementPicker,
    displayName: _t("Screen element picker"),
    supportedTypes: ["json"],
    relatedFields: [{ name: "model", type: "char" }],
};

registry.category("fields").add("acs_element_picker", acsElementPicker);
