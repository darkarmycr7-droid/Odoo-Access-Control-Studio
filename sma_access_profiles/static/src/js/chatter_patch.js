import { Chatter } from "@mail/chatter/web_portal_project/chatter";
import { patch } from "@web/core/utils/patch";
import { acsHidden } from "./acs_rules";

patch(Chatter.prototype, {
    /** @param {"send"|"note"|"activity"} part */
    acsHidden(part) {
        const model = this.state?.thread?.model;
        return acsHidden(model, "chatter") || acsHidden(model, part);
    },
});
