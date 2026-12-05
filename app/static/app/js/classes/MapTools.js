// Fork (UX-42, view-7): a less crowded top-right corner on the 2D map.
//
// 1. One "Add data" button with a short menu replaces the two separate buttons for an
//    overlay file and for a temporary WMS or tile layer. The upstream buttons stay in the page
//    (hidden by fork.css); the menu clicks them, so their behaviour is unchanged.
// 2. The analysis tools that plugins add (measure, contours, object detection) and the crop
//    tool move to a toolbar in the top-left corner, which is otherwise empty.

import L from 'leaflet';
import { _ } from './gettext';
import { isEscape } from './PanelFocus';

export const ADD_OVERLAY_BUTTON = '.leaflet-control-add-overlay-button';
export const ADD_LAYER_BUTTON = '.leaflet-control-add-map-layer-button';

// Selectors of the controls that count as analysis tools
export const TOOL_SELECTORS = [
  '.leaflet-control-measure',
  '.leaflet-control-contours',
  '.leaflet-control-objdetect',
  '.leaflet-control-crop'
];

function menuItem(label, hint, onClick){
  const li = L.DomUtil.create('li');
  const btn = L.DomUtil.create('button', 'add-data-item', li);
  btn.type = 'button';
  btn.setAttribute('role', 'menuitem');
  const name = L.DomUtil.create('span', 'add-data-item-name', btn);
  name.textContent = label;
  const small = L.DomUtil.create('span', 'add-data-item-hint', btn);
  small.textContent = hint;
  btn.addEventListener('click', onClick);
  return li;
}

// Add the "Add data" control. `container` is the map's container element, where the
// upstream buttons live.
export function installAddDataMenu(map, container){
  const AddData = L.Control.extend({
    options: {position: 'topright'},
    onAdd(){
      const el = L.DomUtil.create('div', 'leaflet-control-add-data leaflet-bar leaflet-control');
      L.DomEvent.disableClickPropagation(el);
      const button = L.DomUtil.create('button', 'add-data-button', el);
      button.type = 'button';
      button.title = _("Add data to the map");
      button.setAttribute('aria-label', _("Add data to the map"));
      button.setAttribute('aria-haspopup', 'menu');
      button.setAttribute('aria-expanded', 'false');
      button.innerHTML = '<i class="fa fa-plus" aria-hidden="true"></i>';

      const menu = L.DomUtil.create('ul', 'add-data-menu', el);
      menu.setAttribute('role', 'menu');
      menu.hidden = true;

      const close = (restore) => {
        menu.hidden = true;
        button.setAttribute('aria-expanded', 'false');
        if (restore) button.focus();
      };
      const click = selector => () => {
        close(false);
        const target = container.querySelector(selector);
        if (target) target.click();
      };
      menu.appendChild(menuItem(_("Overlay file"), _("GeoJSON, Shapefile (.zip) or AutoCAD (.dxf)"), click(ADD_OVERLAY_BUTTON)));
      menu.appendChild(menuItem(_("Map layer from a web address"), _("WMS or tile layer, until you reload the page"), click(ADD_LAYER_BUTTON)));
      const note = L.DomUtil.create('li', 'add-data-note', menu);
      note.textContent = _("You can also drop an overlay file anywhere on the map.");

      button.addEventListener('click', () => {
        const opening = menu.hidden;
        menu.hidden = !opening;
        button.setAttribute('aria-expanded', String(opening));
        if (opening) menu.querySelector("button").focus({preventScroll: true});
      });
      el.addEventListener('keydown', e => { if (isEscape(e) && !menu.hidden){ e.stopPropagation(); close(true); } });
      this._outside = e => { if (!el.contains(e.target)) close(false); };
      document.addEventListener('mousedown', this._outside);
      return el;
    },
    onRemove(){
      document.removeEventListener('mousedown', this._outside);
    }
  });
  return new AddData().addTo(map);
}

// Move the analysis tools into a toolbar in the top-left corner, now and as plugins add them.
// Returns {toolbar, remove}.
export function installAnalysisToolbar(map, container){
  const Toolbar = L.Control.extend({
    options: {position: 'topleft'},
    onAdd(){
      const el = L.DomUtil.create('div', 'leaflet-control-analysis-tools leaflet-control');
      el.setAttribute('role', 'toolbar');
      el.setAttribute('aria-label', _("Analysis tools"));
      el.style.display = 'none';
      return el;
    }
  });
  const toolbar = new Toolbar().addTo(map);
  const el = toolbar.getContainer();

  const move = () => {
    TOOL_SELECTORS.forEach(selector => {
      container.querySelectorAll(selector).forEach(tool => {
        if (tool.parentElement !== el && !el.contains(tool)) el.appendChild(tool);
      });
    });
    el.style.display = el.children.length ? '' : 'none';
  };
  const observer = typeof MutationObserver !== 'undefined' ? new MutationObserver(move) : null;
  if (observer) observer.observe(container, {childList: true, subtree: true});
  move();

  return {
    toolbar,
    move,
    remove(){
      if (observer) observer.disconnect();
      toolbar.remove();
    }
  };
}
