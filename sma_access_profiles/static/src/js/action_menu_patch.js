import { patch } from "@web/core/utils/patch";
import { FormController } from "@web/views/form/form_controller";
import { KanbanController } from "@web/views/kanban/kanban_controller";
import { ListController } from "@web/views/list/list_controller";
import { acsHidden } from "./acs_rules";

// action menu item -> rule key
const ITEM_RULES = {
    export: "export",
    duplicate: "duplicate",
    archive: "archive",
    unarchive: "archive",
    delete: "delete",
    addPropertyFieldValue: "properties",
};

function filterItems(items, resModel) {
    for (const [key, rule] of Object.entries(ITEM_RULES)) {
        if (key in items && acsHidden(resModel, rule)) {
            delete items[key];
        }
    }
    return items;
}

for (const Controller of [ListController, KanbanController, FormController]) {
    patch(Controller.prototype, {
        getStaticActionMenuItems() {
            return filterItems(super.getStaticActionMenuItems(...arguments), this.props.resModel);
        },
    });
}
