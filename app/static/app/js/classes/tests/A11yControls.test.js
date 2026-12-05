import { accessibleName, activateOnKey, enhanceVoidLinks, makeButton, labelFormControls, nameMenuButtons } from '../A11yControls';

const html = (s) => { const d = document.createElement('div'); d.innerHTML = s; return d; };

describe('accessibleName', () => {
  it('prefers aria-label, then text, then title, then an inner icon title', () => {
    expect(html('<a aria-label="A" title="T">x</a>').firstChild && accessibleName(html('<a aria-label="A" title="T">x</a>').firstChild)).toBe('A');
    expect(accessibleName(html('<a title="T">Text</a>').firstChild)).toBe('Text');
    expect(accessibleName(html('<a title="T"><i></i></a>').firstChild)).toBe('T');
    expect(accessibleName(html('<a><i title="Inner"></i></a>').firstChild)).toBe('Inner');
    expect(accessibleName(html('<a><i></i></a>').firstChild)).toBe('');
  });
});

describe('enhanceVoidLinks', () => {
  it('gives javascript:void links the button role and a name from their icon', () => {
    const root = html('<a href="javascript:void(0)"><i title="Zoom To"></i></a><a href="/x">Go</a><a href="javascript:void(0);" role="menuitem">M</a>');
    expect(enhanceVoidLinks(root)).toBe(1);
    const [a, plain, withRole] = root.querySelectorAll('a');
    expect(a.getAttribute('role')).toBe('button');
    expect(a.getAttribute('aria-label')).toBe('Zoom To');
    expect(plain.getAttribute('role')).toBeNull();
    expect(withRole.getAttribute('role')).toBe('menuitem');
  });

  it('does not rename a link that has visible text', () => {
    const root = html('<a href="javascript:void(0)" title="Tip">Visible</a>');
    enhanceVoidLinks(root);
    expect(root.firstChild.getAttribute('aria-label')).toBeNull();
  });
});

describe('activateOnKey', () => {
  const press = (el, key) => { const e = {key, target: el, preventDefault: jest.fn()}; activateOnKey(e); return e; };

  it('clicks a role=button element on Space', () => {
    const el = html('<a href="javascript:void(0)" role="button"></a>').firstChild;
    el.click = jest.fn();
    const e = press(el, ' ');
    expect(el.click).toHaveBeenCalled();
    expect(e.preventDefault).toHaveBeenCalled();
  });

  it('clicks a non-link button on Enter but leaves links to the browser', () => {
    const h3 = html('<h3 role="button"></h3>').firstChild;
    h3.click = jest.fn();
    press(h3, 'Enter');
    expect(h3.click).toHaveBeenCalledTimes(1);
    const a = html('<a role="button"></a>').firstChild;
    a.click = jest.fn();
    press(a, 'Enter');
    expect(a.click).not.toHaveBeenCalled();
  });

  it('ignores elements that are not buttons', () => {
    const el = html('<input>').firstChild;
    el.click = jest.fn();
    press(el, ' ');
    expect(el.click).not.toHaveBeenCalled();
  });
});

describe('makeButton', () => {
  it('adds role, tab stop and name to a heading, and leaves existing roles alone', () => {
    const h = html('<h3></h3>').firstChild;
    expect(makeButton(h, 'Appearance')).toBe(true);
    expect(h.getAttribute('role')).toBe('button');
    expect(h.getAttribute('tabindex')).toBe('0');
    expect(h.getAttribute('aria-label')).toBe('Appearance');
    expect(makeButton(h, 'x')).toBe(false);
  });
});

describe('labelFormControls', () => {
  it('names a field by the label beside it, or its title, and leaves labelled fields alone', () => {
    const root = html('<label>Min:</label> <input id="a"><select id="b" title="Coordinate system"></select><label for="c">Own</label><input id="c"><input id="d" aria-label="Keep">');
    expect(labelFormControls(root)).toBe(2);
    expect(root.querySelector('#a').getAttribute('aria-label')).toBe('Min');
    expect(root.querySelector('#b').getAttribute('aria-label')).toBe('Coordinate system');
    expect(root.querySelector('#c').getAttribute('aria-label')).toBeNull();
    expect(root.querySelector('#d').getAttribute('aria-label')).toBe('Keep');
  });
});

describe('nameMenuButtons', () => {
  it('names the download icon button and the caret of a split button', () => {
    const root = html('<button data-toggle="dropdown"><i class="glyphicon glyphicon-download"></i></button><button data-toggle="dropdown"><span class="caret"></span></button><button data-toggle="dropdown">Export</button>');
    expect(nameMenuButtons(root)).toBe(2);
    const [dl, caret, text] = root.querySelectorAll('button');
    expect(dl.getAttribute('aria-label')).toBe('Download');
    expect(caret.getAttribute('aria-label')).toBe('Show more options');
    expect(text.getAttribute('aria-label')).toBeNull();
  });
});
