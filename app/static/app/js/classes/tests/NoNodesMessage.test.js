import { noNodesMessage } from '../NoNodesMessage';

describe('noNodesMessage', () => {
  beforeEach(() => {
    global.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    window.interpolate = global.interpolate;
  });

  it('tells a researcher to contact support, not to edit object permissions', () => {
    const html = noNodesMessage();
    expect(html).toMatch(/Your account cannot reach a processing node yet/);
    expect(html).toMatch(/mailto:dso@tacc\.utexas\.edu/);
    // the administrator's steps are folded away, not the headline
    expect(html).toMatch(/<details class="no-nodes-admin"><summary>For administrators<\/summary>/);
    expect(html.indexOf('Object Permissions')).toBeGreaterThan(html.indexOf('For administrators'));
  });

  it('lists the nodes it tried, escaped', () => {
    const html = noNodesMessage([{ url: 'https://n.example/?a=1&b="2"', label: '<b>Node</b>' }]);
    expect(html).toMatch(/We tried to reach/);
    expect(html).toContain('&lt;b&gt;Node&lt;&#x2F;b&gt;');
    expect(html).not.toContain('<b>Node</b>');
  });
});
