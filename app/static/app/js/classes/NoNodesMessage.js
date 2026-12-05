import Utils from './Utils';
import { _, interpolate } from './gettext';

// Message for "no usable processing nodes" (WS1.3, setup-9). Returns HTML for the form's
// error area; node labels and URLs are escaped by Utils.html. Researchers are told to ask for
// help; the administrator's steps stay behind a "For administrators" fold-out.

const SUPPORT_EMAIL = "dso@tacc.utexas.edu";

export function noNodesMessage(nodes){
  const tried = Array.isArray(nodes) && nodes.length > 0
    ? "<p>" + _("We tried to reach:") + "</p><ul>" + nodes.map(n => Utils.html`<li><a href="${n.url}">${n.label}</a></li>`).join("") + "</ul>"
    : "";
  const support = Utils.html`<a href="mailto:${SUPPORT_EMAIL}">${SUPPORT_EMAIL}</a>`;
  return "<p><strong>" + _("Your account cannot reach a processing node yet.") + "</strong></p>"
    + "<p>" + interpolate(_("Contact TACC support at %(email)s and say you cannot start tasks. If a node was just brought back online, wait about 30 seconds and reload this page."), { email: support }) + "</p>"
    + tried
    + "<details class=\"no-nodes-admin\"><summary>" + _("For administrators") + "</summary>"
    + "<p>" + _("Make sure that at least one processing node is reachable and that the user may view it: Administration, Processing Nodes, select the node, Object Permissions, Add User/Group, and check CAN VIEW PROCESSING NODE.") + "</p></details>";
}

const NoNodesMessage = { noNodesMessage };

export default NoNodesMessage;
