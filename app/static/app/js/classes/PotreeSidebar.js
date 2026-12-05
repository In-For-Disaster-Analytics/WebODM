// Fork (UX-43, view-6): keyboard and screen reader support for the 3D view's sidebar.
//
// The sidebar is Potree's (vendor code that we do not edit): its section headings are
// clickable <h3>, its tools are clickable <img>, and its render canvas takes a tab index
// above zero. After Potree has built the sidebar, this gives those elements button roles,
// names and key handling, and keeps doing so as Potree adds more.

import { _ } from './gettext';
import { accessibleName, makeButton, activateOnKey } from './A11yControls';

const HEADINGS = '#potree_menu > h3, #potree_menu > .accordion > h3';
const PICTURE_BUTTONS = '#potree_sidebar_container img, #potree_quick_buttons img';

function nameOf(el){
  return (el.getAttribute('alt') || el.getAttribute('title') || '').trim();
}

// A heading cannot take the button role, so its content moves into a real <button> inside it.
// A click on the button bubbles to the heading, where Potree's own handler opens or closes the
// section; Enter and Space on the button produce that click natively.
function enhanceHeading(h){
  let button = h.querySelector(':scope > button.potree-heading-button');
  if (!button){
    button = h.ownerDocument.createElement('button');
    button.type = 'button';
    button.className = 'potree-heading-button';
    while (h.firstChild) button.appendChild(h.firstChild);
    h.appendChild(button);
  }
  const panel = h.nextElementSibling;
  if (panel && !panel.id) panel.id = (h.id || 'potree_section') + '_panel';
  if (panel) button.setAttribute('aria-controls', panel.id);
  const visible = !!panel && panel.style.display !== 'none';
  button.setAttribute('aria-expanded', visible ? 'true' : 'false');
}

// <li> must sit in a list; Potree puts some straight into a <div>
function enhanceOrphanItems(root){
  root.querySelectorAll('li').forEach(li => {
    const parent = li.parentElement;
    if (parent && parent.tagName !== 'UL' && parent.tagName !== 'OL' && !parent.getAttribute('role')) parent.setAttribute('role', 'list');
  });
}

function enhancePicture(img){
  const label = nameOf(img) || (img.className.indexOf('potree_menu_toggle') !== -1 ? _("Show or hide the sidebar") : '') ||
    (img.id === 'potree_map_toggle' ? _("Show or hide the map") : '');
  // Potree adds titles after the first pass (translation), so an empty alt is filled in later
  if (label ? !img.getAttribute('alt') : !img.hasAttribute('alt')) img.setAttribute('alt', label);
  if (!label && !accessibleName(img)) return;
  makeButton(img, label);
  if (label && !img.getAttribute('aria-label')) img.setAttribute('aria-label', label);
}

function enhanceInputs(root){
  root.querySelectorAll('input:not([type=hidden]), select').forEach(el => {
    if (el.labels && el.labels.length) return;
    if (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby')) return;
    const label = el.getAttribute('title') || el.getAttribute('placeholder') ||
      (el.id ? el.id.replace(/^(txt|btn|sld|chk|colorPicker)/, '').replace(/_/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2').trim() : '');
    if (label) el.setAttribute('aria-label', label);
  });
}

export function enhanceSidebar(root){
  if (!root) return;
  root.querySelectorAll(HEADINGS).forEach(enhanceHeading);
  root.querySelectorAll(PICTURE_BUTTONS).forEach(enhancePicture);
  enhanceInputs(root);
  enhanceOrphanItems(root);
  root.querySelectorAll('canvas').forEach(canvas => {
    if (canvas.tabIndex > 0) canvas.tabIndex = 0;
    // The 3D picture is the canvas Potree draws straight into the render area
    if (canvas.parentElement && canvas.parentElement.id === 'potree_render_area' && !canvas.getAttribute('aria-label')){
      canvas.setAttribute('aria-label', _("3D view. Drag to look around, scroll to zoom."));
    }
  });
}

// Enhance now and whenever Potree changes the sidebar or the render area. Returns a function
// that stops watching.
export function watchSidebar(sidebar, renderArea, doc = document){
  if (!sidebar) return () => {};
  let pending = false;
  const run = () => {
    pending = false;
    enhanceSidebar(sidebar);
    if (renderArea) enhanceSidebar(renderArea);
    const quick = doc.getElementById('potree_quick_buttons');
    if (quick) enhanceSidebar(quick);
  };
  const schedule = () => {
    if (pending) return;
    pending = true;
    setTimeout(run, 50);
  };
  const observer = typeof MutationObserver !== 'undefined' ? new MutationObserver(schedule) : null;
  if (observer){
    observer.observe(sidebar, {childList: true, subtree: true, attributes: true, attributeFilter: ['style']});
    if (renderArea) observer.observe(renderArea, {childList: true});
  }
  sidebar.addEventListener('keydown', activateOnKey);
  run();
  return () => {
    if (observer) observer.disconnect();
    sidebar.removeEventListener('keydown', activateOnKey);
  };
}
