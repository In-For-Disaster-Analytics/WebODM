import { focusFirstControl, isEscape, containsFocus } from '../PanelFocus';

describe('PanelFocus', () => {
  it('focuses the first control, or the panel when it has none', () => {
    document.body.innerHTML = '<div id="p" tabindex="-1"><button id="b">x</button></div><div id="q" tabindex="-1">text</div>';
    focusFirstControl(document.getElementById('p'));
    expect(document.activeElement.id).toBe('b');
    expect(containsFocus(document.getElementById('p'))).toBe(true);
    focusFirstControl(document.getElementById('q'));
    expect(document.activeElement.id).toBe('q');
    expect(focusFirstControl(null)).toBe(false);
  });

  it('knows Esc', () => {
    expect(isEscape({key: 'Escape'})).toBe(true);
    expect(isEscape({key: 'Esc'})).toBe(true);
    expect(isEscape({keyCode: 27})).toBe(true);
    expect(isEscape({key: 'a'})).toBe(false);
  });
});
