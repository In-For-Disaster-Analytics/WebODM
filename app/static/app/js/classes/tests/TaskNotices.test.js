import TaskNotices from '../TaskNotices';

describe('TaskNotices.statusChanged (fork UX-36)', () => {
  const originalNotification = window.Notification;
  const originalInterpolate = window.interpolate;
  let shown;

  beforeAll(() => {
    window.interpolate = (text, params) => text.replace(/%\((\w+)\)s/g, (m, k) => params[k]);
  });
  afterAll(() => { window.interpolate = originalInterpolate; });

  const fakeNotification = permission => {
    shown = [];
    const N = function(text){ shown.push(text); };
    N.permission = permission;
    N.requestPermission = jest.fn();
    window.Notification = N;
    return N;
  };

  let hasFocus;
  beforeEach(() => {
    document.title = 'WebODM';
    shown = [];
    window.Notification = undefined;
    // The user is on another tab or window unless a test says otherwise
    hasFocus = jest.spyOn(document, 'hasFocus').mockReturnValue(false);
  });
  afterEach(() => {
    TaskNotices.restoreTitle();
    window.Notification = originalNotification;
    hasFocus.mockRestore();
  });

  it('does nothing while the user is looking at the page', () => {
    hasFocus.mockReturnValue(true);
    fakeNotification('granted');
    expect(TaskNotices.statusChanged(20, { id: 1, name: 'Field A', status: 40 })).toBe(false);
    expect(document.title).toBe('WebODM');
    expect(shown).toEqual([]);
  });

  it('changes the tab title when a task reaches a final state', () => {
    expect(TaskNotices.statusChanged(20, { id: 1, name: 'Field A', status: 40 })).toBe(true);
    expect(document.title).toBe('● Field A finished - WebODM');
  });

  it('names failed and canceled tasks, and falls back to the task number', () => {
    TaskNotices.statusChanged(20, { id: 7, name: null, status: 30 });
    expect(document.title).toMatch(/Task #7 failed/);
    TaskNotices.restoreTitle();
    TaskNotices.statusChanged(20, { id: 7, name: 'B', status: 50 });
    expect(document.title).toMatch(/B was canceled/);
  });

  it('does not change anything without a transition to a final state', () => {
    expect(TaskNotices.statusChanged(40, { id: 1, status: 40 })).toBe(false);
    expect(TaskNotices.statusChanged(10, { id: 1, status: 20 })).toBe(false);
    expect(document.title).toBe('WebODM');
  });

  it('restores the title when the user comes back', () => {
    TaskNotices.statusChanged(20, { id: 1, name: 'A', status: 40 });
    window.dispatchEvent(new Event('focus'));
    expect(document.title).toBe('WebODM');
  });

  it('keeps the original title across several finished tasks', () => {
    TaskNotices.statusChanged(20, { id: 1, name: 'A', status: 40 });
    TaskNotices.statusChanged(20, { id: 2, name: 'B', status: 40 });
    window.dispatchEvent(new Event('focus'));
    expect(document.title).toBe('WebODM');
  });

  it('shows a browser notification only when permission was already granted', () => {
    const N = fakeNotification('granted');
    TaskNotices.statusChanged(20, { id: 1, name: 'A', status: 40 });
    expect(shown).toEqual(['A finished']);
    expect(N.requestPermission).not.toHaveBeenCalled();
  });

  it('is silent when permission is denied, not yet asked, or unsupported', () => {
    ['denied', 'default'].forEach(p => {
      const N = fakeNotification(p);
      TaskNotices.statusChanged(20, { id: 1, name: 'A', status: 40 });
      expect(shown).toEqual([]);
      expect(N.requestPermission).not.toHaveBeenCalled();
      TaskNotices.restoreTitle();
    });
    window.Notification = undefined;
    expect(() => TaskNotices.statusChanged(20, { id: 1, status: 40 })).not.toThrow();
  });
});
