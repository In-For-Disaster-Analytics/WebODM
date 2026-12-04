// The module registers itself with the global jQuery on load, so it is required after setting it.
global.$ = require('jquery');
const TapisTokenManager = require('../TapisTokenManager').default;

describe('TapisTokenManager session text (fork AUTH-02)', () => {
  const originalInterpolate = window.interpolate;
  beforeEach(() => {
    // The jest setup mocks Django's interpolate as a no-op: use a named-placeholder one.
    window.interpolate = (text, params) => text.replace(/%\((\w+)\)s/g, (m, k) => params[k]);
    window.tapisTokenInfo = null;
  });
  afterEach(() => { window.interpolate = originalInterpolate; });

  it('says what happens to runs already on Lonestar6', () => {
    const manager = new TapisTokenManager();
    expect(manager.warningText(7)).toBe(
      "Your Tapis session will expire in 7 minute(s). You will be logged out when it expires. Runs already on Lonestar6 keep running after you sign out. Sign in again to restart or resume a run.");
  });
});
