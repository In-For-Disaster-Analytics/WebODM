import { enhanceSidebar, watchSidebar } from '../PotreeSidebar';

const sidebar = () => {
  document.body.innerHTML = `
    <div id="potree_quick_buttons"><img class="potree_menu_toggle" src="a.svg"><img id="potree_map_toggle" src="b.svg"></div>
    <div id="potree_sidebar_container">
      <div id="potree_menu" class="accordion">
        <h3 id="menu_tools"><span>Tools</span></h3>
        <div id="tools_panel" style="display: none;"><img class="button-icon" src="m.svg" title="Distance measurement"><img src="deco.svg"></div>
        <h3 id="menu_scene"><span>Scene</span></h3>
        <div style="display: block;"><input id="txtGpsTime"><label>Name <input id="named"></label></div>
      </div>
    </div>
    <div id="render"><div class="ol-viewport"><canvas tabindex="2222"></canvas></div><div id="potree_render_area"><canvas tabindex="2222"></canvas></div></div>`;
  return document.getElementById('potree_sidebar_container');
};

describe('enhanceSidebar (view-6)', () => {
  it('gives section headings a button role and the open or closed state', () => {
    const root = sidebar();
    enhanceSidebar(root);
    const [tools, scene] = root.querySelectorAll('h3');
    const toolsButton = tools.querySelector('button');
    expect(tools.getAttribute('role')).toBeNull();
    expect(toolsButton.textContent).toBe('Tools');
    expect(toolsButton.type).toBe('button');
    expect(toolsButton.getAttribute('aria-expanded')).toBe('false');
    expect(toolsButton.getAttribute('aria-controls')).toBe('tools_panel');
    expect(scene.querySelector('button').getAttribute('aria-expanded')).toBe('true');
    enhanceSidebar(root);
    expect(tools.querySelectorAll('button').length).toBe(1);
  });

  it('names tool pictures from their title and leaves unnamed ones decorative', () => {
    const root = sidebar();
    enhanceSidebar(root);
    const [tool, deco] = root.querySelectorAll('img');
    expect(tool.getAttribute('role')).toBe('button');
    expect(tool.getAttribute('alt')).toBe('Distance measurement');
    expect(tool.getAttribute('aria-label')).toBe('Distance measurement');
    expect(deco.getAttribute('alt')).toBe('');
    expect(deco.getAttribute('role')).toBeNull();
  });

  it('names unlabelled inputs and brings the canvas into the normal tab order', () => {
    const root = sidebar();
    enhanceSidebar(root);
    expect(root.querySelector('#txtGpsTime').getAttribute('aria-label')).toBe('Gps Time');
    expect(root.querySelector('#named').getAttribute('aria-label')).toBeNull();
    const area = document.getElementById('render');
    enhanceSidebar(area);
    const [map, scene] = area.querySelectorAll('canvas');
    expect(map.tabIndex).toBe(0);
    expect(scene.tabIndex).toBe(0);
    expect(scene.getAttribute('aria-label')).toMatch(/3D view/);
    expect(map.getAttribute('aria-label')).toBeNull();
  });
});

describe('late titles', () => {
  it('turns an empty alt into the name once Potree adds the title', () => {
    const root = sidebar();
    const img = root.querySelector('#tools_panel img.button-icon');
    img.removeAttribute('title');
    enhanceSidebar(root);
    expect(img.getAttribute('alt')).toBe('');
    expect(img.getAttribute('role')).toBeNull();
    img.setAttribute('title', 'Angle measurement');
    enhanceSidebar(root);
    expect(img.getAttribute('alt')).toBe('Angle measurement');
    expect(img.getAttribute('role')).toBe('button');
  });
});

describe('orphan list items', () => {
  it('marks the container of a list item that is not in a list', () => {
    const root = sidebar();
    root.querySelector('#tools_panel').insertAdjacentHTML('beforeend', '<li>x</li>');
    enhanceSidebar(root);
    expect(root.querySelector('#tools_panel').getAttribute('role')).toBe('list');
  });
});

describe('watchSidebar', () => {
  it('enhances at once, covers the quick buttons, and stops cleanly', () => {
    const root = sidebar();
    const stop = watchSidebar(root, document.getElementById('render'));
    expect(root.querySelector('h3 > button').getAttribute('aria-expanded')).toBe('false');
    const quick = document.querySelectorAll('#potree_quick_buttons img');
    expect(quick[0].getAttribute('aria-label')).toMatch(/sidebar/);
    expect(quick[1].getAttribute('aria-label')).toMatch(/map/);
    expect(() => stop()).not.toThrow();
  });

  it('does nothing without a sidebar', () => {
    expect(() => watchSidebar(null)()).not.toThrow();
  });
});
