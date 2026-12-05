import { _ } from './gettext';

// Fork (UX-47, share-4): the parts of the Upstream plugin's map control that do not need
// the map, so they can be tested alone. coreplugins/upstream/public/app.jsx uses them.

// The Upstream setup belongs to the project, not to the person who opens the panel.
export function confirmChangeInstance(){
  return window.confirm(_("Change the Upstream instance? This removes the current setup for everyone who uses this project."));
}

// Gives the control's link an icon, a visible label and a name for screen readers.
export function decorateSettingsButton(btn){
  const name = _("Upstream sensor overlay settings");
  btn.title = name;
  btn.setAttribute('role', 'button');
  btn.setAttribute('aria-label', name);
  btn.innerHTML = '<i class="fa fa-cog" aria-hidden="true"></i>'
    + '<span class="upstream-settings-label"></span>';
  btn.querySelector('.upstream-settings-label').textContent = _("Sensors");
  return btn;
}
