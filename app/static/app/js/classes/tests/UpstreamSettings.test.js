import { confirmChangeInstance, decorateSettingsButton } from '../UpstreamSettings';

describe('UpstreamSettings', () => {
  it('gives the control an icon, a visible label and an accessible name', () => {
    const btn = decorateSettingsButton(document.createElement('a'));
    expect(btn.querySelector('i.fa-cog')).not.toBeNull();
    expect(btn.querySelector('.upstream-settings-label').textContent).toBe('Sensors');
    expect(btn.getAttribute('aria-label')).toBe('Upstream sensor overlay settings');
    expect(btn.getAttribute('role')).toBe('button');
    expect(btn.title).toBe('Upstream sensor overlay settings');
  });

  describe('confirmChangeInstance', () => {
    let confirm;
    beforeEach(() => { confirm = jest.spyOn(window, 'confirm'); });
    afterEach(() => confirm.mockRestore());

    it('says who is affected', () => {
      confirm.mockReturnValue(false);
      confirmChangeInstance();
      expect(confirm.mock.calls[0][0]).toMatch(/everyone who uses this project/);
    });

    it('returns the answer', () => {
      confirm.mockReturnValue(false);
      expect(confirmChangeInstance()).toBe(false);
      confirm.mockReturnValue(true);
      expect(confirmChangeInstance()).toBe(true);
    });
  });
});
