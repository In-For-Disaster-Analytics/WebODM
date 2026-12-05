// Fork (UX-41, A11Y-3): keyboard and screen reader support for the clickable links that
// upstream writes as <a href="javascript:void(0)"> and Potree writes as <img>/<h3>.
//
// Upstream's markup stays as it is. After render, each such element gets role="button", a
// name and a tab stop, and Enter and Space activate it. Doing it here, in one place, keeps
// the many upstream files free of per-link edits.

import { _ } from './gettext';

const VOID_LINK = 'a[href^="javascript:"]';

// A short name for an icon-only control: its own label or title, the text it shows, or the
// title/alt of an icon or picture inside it. "" when there is none.
export function accessibleName(el){
  const own = (el.getAttribute('aria-label') || '').trim();
  if (own) return own;
  const text = (el.textContent || '').trim();
  if (text) return text;
  const title = (el.getAttribute('title') || '').trim();
  if (title) return title;
  const inner = el.querySelector('[title], img[alt], [aria-label]');
  if (inner){
    return (inner.getAttribute('aria-label') || inner.getAttribute('title') || inner.getAttribute('alt') || '').trim();
  }
  return '';
}

// Enter is already handled for links; Space is not. Buttons made of other elements need both.
export function activateOnKey(e){
  if (e.defaultPrevented) return; // another handler (for example the sidebar's) already activated it
  // A held key repeats keydown: activate once, as a native button does. Shortcuts with
  // Ctrl/Meta/Alt and IME composition belong to the page, not to this handler.
  if (e.repeat || e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return;
  const t = e.target;
  if (!t || !t.getAttribute || t.getAttribute('role') !== 'button') return;
  if (e.key === ' ' || e.key === 'Spacebar' || (e.key === 'Enter' && t.tagName !== 'A')){
    e.preventDefault();
    t.click();
  }
}

// Make one element behave as a named button. Does nothing to elements that already have a role.
export function makeButton(el, label){
  if (!el || el.getAttribute('role')) return false;
  el.setAttribute('role', 'button');
  if (!el.hasAttribute('tabindex') && el.tagName !== 'A' && el.tagName !== 'BUTTON') el.setAttribute('tabindex', '0');
  if (label && !accessibleName(el)) el.setAttribute('aria-label', label);
  return true;
}

export function enhanceVoidLinks(root){
  if (!root || !root.querySelectorAll) return 0;
  let count = 0;
  const links = root.matches && root.matches(VOID_LINK) ? [root] : [];
  links.push(...root.querySelectorAll(VOID_LINK));
  links.forEach(a => {
    if (a.getAttribute('role')) return;
    a.setAttribute('role', 'button');
    const name = accessibleName(a);
    if (name && !a.getAttribute('aria-label') && !(a.textContent || '').trim()) a.setAttribute('aria-label', name);
    count++;
  });
  count += labelFormControls(root) + nameMenuButtons(root);
  return count;
}

// The elements under root that match, and root itself when it matches (an added node can be
// the field or button itself).
function withRoot(root, selector){
  const found = Array.from(root.querySelectorAll(selector));
  if (root.matches && root.matches(selector)) found.unshift(root);
  return found;
}

// A form field next to a <label> that is not tied to it (for example Min: and Max: beside the
// histogram's inputs) is named by that label's text, or else by its title.
export function labelFormControls(root){
  if (!root || !root.querySelectorAll) return 0;
  let count = 0;
  withRoot(root, 'input:not([type=hidden]), select, textarea').forEach(el => {
    if ((el.labels && el.labels.length) || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby')) return;
    const prev = el.previousElementSibling;
    const text = prev && prev.tagName === 'LABEL' ? prev.textContent : '';
    const name = (text || el.getAttribute('title') || '').replace(/:\s*$/, '').trim();
    if (name){
      el.setAttribute('aria-label', name);
      count++;
    }
  });
  return count;
}

// Icon-only buttons that open a menu: the download icon and the caret of a split button.
export function nameMenuButtons(root){
  if (!root || !root.querySelectorAll) return 0;
  let count = 0;
  withRoot(root, 'button[data-toggle="dropdown"]').forEach(b => {
    if (accessibleName(b)) return;
    b.setAttribute('aria-label', b.querySelector('.glyphicon-download') ? _("Download") : _("Show more options"));
    count++;
  });
  return count;
}

let installed = false;

// Watch the page for new void links. Safe to call more than once.
export function installVoidLinkButtons(doc = document){
  if (installed || !doc || !doc.body) return false;
  installed = true;
  enhanceVoidLinks(doc.body);
  doc.addEventListener('keydown', activateOnKey);
  if (typeof MutationObserver !== 'undefined'){
    const observer = new MutationObserver(mutations => {
      mutations.forEach(m => m.addedNodes.forEach(n => { if (n.nodeType === 1) enhanceVoidLinks(n); }));
    });
    observer.observe(doc.body, {childList: true, subtree: true});
  }
  return true;
}

export function _resetForTests(){ installed = false; }
