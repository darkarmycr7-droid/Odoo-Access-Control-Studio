import { session } from "@web/session";

/**
 * Restrictions of the current user that the browser applies (sent once with the session).
 * The server enforces the same rules: this only keeps the screens tidy.
 */
export function acsHidden(resModel, key) {
    const rules = session.acs_rules;
    if (!rules) {
        return false;
    }
    if (rules.global?.[key]) {
        return true;
    }
    return Boolean(resModel && rules.models?.[resModel]?.[key]);
}
