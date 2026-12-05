import L from 'leaflet';
import { installAddDataMenu, installAnalysisToolbar, ADD_OVERLAY_BUTTON, ADD_LAYER_BUTTON } from '../MapTools';

const setup = () => {
  const container = document.createElement('div');
  container.style.width = '400px';
  container.style.height = '300px';
  document.body.appendChild(container);
  const map = L.map(container).setView([0, 0], 2);
  return {container, map};
};

describe('installAddDataMenu (view-7)', () => {
  it('opens a menu whose items click the upstream buttons', () => {
    const {container, map} = setup();
    const overlay = document.createElement('a');
    overlay.className = ADD_OVERLAY_BUTTON.slice(1);
    const layer = document.createElement('a');
    layer.className = ADD_LAYER_BUTTON.slice(1);
    overlay.click = jest.fn();
    layer.click = jest.fn();
    container.appendChild(overlay);
    container.appendChild(layer);

    installAddDataMenu(map, container);
    const button = container.querySelector('.add-data-button');
    const menu = container.querySelector('.add-data-menu');
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(menu.hidden).toBe(true);
    button.click();
    expect(button.getAttribute('aria-expanded')).toBe('true');
    expect(menu.hidden).toBe(false);
    const items = menu.querySelectorAll('button.add-data-item');
    expect(items).toHaveLength(2);
    items[0].click();
    expect(overlay.click).toHaveBeenCalledTimes(1);
    expect(menu.hidden).toBe(true);
    button.click();
    items[1].click();
    expect(layer.click).toHaveBeenCalledTimes(1);
    expect(menu.textContent).toMatch(/drop an overlay file/);
    map.remove();
  });

  it('closes on Esc and gives focus back to its button', () => {
    const {container, map} = setup();
    installAddDataMenu(map, container);
    const button = container.querySelector('.add-data-button');
    button.click();
    container.querySelector('.leaflet-control-add-data').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
    expect(container.querySelector('.add-data-menu').hidden).toBe(true);
    expect(document.activeElement).toBe(button);
    map.remove();
  });
});

describe('installAnalysisToolbar (view-7)', () => {
  it('moves the analysis tools to the top-left toolbar and leaves the rest', () => {
    const {container, map} = setup();
    const measure = document.createElement('div');
    measure.className = 'leaflet-control-measure leaflet-control';
    const crop = document.createElement('div');
    crop.className = 'crop-button leaflet-control-crop leaflet-control';
    const layers = document.createElement('div');
    layers.className = 'leaflet-control-layers-control leaflet-control';
    const right = container.querySelector('.leaflet-top.leaflet-right');
    [measure, crop, layers].forEach(e => right.appendChild(e));

    const result = installAnalysisToolbar(map, container);
    const toolbar = container.querySelector('.leaflet-control-analysis-tools');
    expect(toolbar.getAttribute('role')).toBe('toolbar');
    expect(toolbar.contains(measure)).toBe(true);
    expect(toolbar.contains(crop)).toBe(true);
    expect(toolbar.contains(layers)).toBe(false);
    expect(toolbar.parentElement.className).toMatch(/leaflet-left/);
    result.remove();
    map.remove();
  });

  it('stays hidden while there are no tools', () => {
    const {container, map} = setup();
    installAnalysisToolbar(map, container);
    expect(container.querySelector('.leaflet-control-analysis-tools').style.display).toBe('none');
    map.remove();
  });
});
