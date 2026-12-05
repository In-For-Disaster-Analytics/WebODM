// Fork (UX-06, view-3): focus handling for a panel that opens over the map.
// Focus moves into the panel when it opens, Esc closes it, and focus goes back to the
// button that opened it.

const FOCUSABLE = 'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function focusFirstControl(panel){
  if (!panel) return false;
  const target = panel.querySelector(FOCUSABLE) || panel;
  if (target.focus) target.focus({preventScroll: true}); // focusing inside the map must not scroll the map
  return true;
}

export function isEscape(e){
  return e && (e.key === 'Escape' || e.key === 'Esc' || e.keyCode === 27);
}

export function containsFocus(panel, doc = document){
  return !!panel && panel.contains(doc.activeElement);
}
