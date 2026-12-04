import React from 'react';
import { shallow } from 'enzyme';
import TaskStatus, { formatAgo } from '../TaskStatus';

describe('<TaskStatus /> (fork UX-29, WS1.8)', () => {
  beforeEach(() => {
    window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    global.interpolate = window.interpolate;
    jest.useFakeTimers();
  });
  afterEach(() => jest.useRealTimers());

  it('shows the % as text and a progressbar with its ARIA (wait-2)', () => {
    const w = shallow(<TaskStatus text="Processing" progress={41.6} type="done" />);
    expect(w.find('.fork-status-percent').text().trim()).toBe('42%');
    const bar = w.find('[role="progressbar"]');
    expect(bar.prop('aria-valuenow')).toBe(42);
    expect(bar.prop('aria-valuemin')).toBe(0);
    expect(bar.prop('aria-valuemax')).toBe(100);
    expect(bar.prop('aria-label')).toBe('Processing');
    expect(bar.find('span').prop('style').width).toBe('42%');
  });

  it('has no bar without progress, and clamps out-of-range values', () => {
    expect(shallow(<TaskStatus text="Completed" />).find('[role="progressbar"]').exists()).toBe(false);
    expect(shallow(<TaskStatus text="Processing" progress={NaN} />).find('[role="progressbar"]').exists()).toBe(false);
    expect(shallow(<TaskStatus text="Processing" progress={180} />).find('[role="progressbar"]').prop('aria-valuenow')).toBe(100);
  });

  it('has a polite live region holding the status text (wait-2)', () => {
    const w = shallow(<TaskStatus text="Processing" progress={10} />);
    const live = w.find('[aria-live="polite"]');
    expect(live.prop('role')).toBe('status');
    expect(live.text()).toBe('Processing');
  });

  it('keeps a short word for phones (wait-5)', () => {
    const w = shallow(<TaskStatus text="Waiting to start processing..." shortText="Waiting" />);
    expect(w.find('.fork-status-short').text().trim()).toBe('Waiting');
    expect(w.find('.fork-status-full').text().trim()).toBe('Waiting to start processing...');
  });

  it('formats the age of the last refresh (wait-4)', () => {
    expect(formatAgo(2000)).toBe('just now');
    expect(formatAgo(25000)).toBe('25 s ago');
    expect(formatAgo(120000)).toBe('2 min ago');
    expect(formatAgo(3 * 3600 * 1000)).toBe('3 h ago');
  });

  it('shows "Updated ... ago" for a refreshing row and nothing otherwise (wait-4)', () => {
    const now = Date.now();
    const w = shallow(<TaskStatus text="Processing" updatedAt={now - 5000} />);
    expect(w.find('.fork-status-updated').text()).toBe('Updated just now');
    expect(w.find('.fork-status-updated').hasClass('stale')).toBe(false);
    expect(shallow(<TaskStatus text="Completed" />).find('.fork-status-updated').exists()).toBe(false);
  });

  it('goes stale when refreshes keep failing, or the last one is old (wait-4)', () => {
    const now = Date.now();
    const failing = shallow(<TaskStatus text="Processing" updatedAt={now - 5000} refreshFailures={2} />);
    expect(failing.find('.fork-status-updated').hasClass('stale')).toBe(true);
    expect(failing.find('.fork-status-updated').text()).toContain('Not updating');
    expect(failing.find('[aria-live="polite"]').text()).toBe('Not updating');
    const old = shallow(<TaskStatus text="Processing" updatedAt={now - 120000} />);
    expect(old.find('.fork-status-updated').hasClass('stale')).toBe(true);
    expect(old.find('.fork-status-updated').text()).toContain('2 min ago');
    const one = shallow(<TaskStatus text="Processing" updatedAt={now - 5000} refreshFailures={1} />);
    expect(one.find('.fork-status-updated').hasClass('stale')).toBe(false);
  });

  it('ticks, so the age keeps moving between refreshes', () => {
    const start = Date.now();
    const nowSpy = jest.spyOn(Date, 'now').mockReturnValue(start);
    const w = shallow(<TaskStatus text="Processing" updatedAt={start} />);
    expect(w.find('.fork-status-updated').text()).toBe('Updated just now');
    nowSpy.mockReturnValue(start + 30000);
    jest.advanceTimersByTime(30000);
    w.update();
    expect(w.find('.fork-status-updated').text()).toMatch(/Updated \d+ s ago/);
    w.unmount();
    nowSpy.mockRestore();
  });

  it('renders extra lines and a secondary block, and nothing when empty (lifecycle extension point)', () => {
    const w = shallow(<TaskStatus text="Queued" extraLines={['Position 3 in the queue', null, <b key="x">Submitted 10:02</b>]}
                                  secondary={<a href="/login">Log in to Tapis</a>} />);
    expect(w.find('.fork-status-line')).toHaveLength(2);
    expect(w.find('.fork-status-line').first().text()).toBe('Position 3 in the queue');
    expect(w.find('.fork-status-secondary a').text()).toBe('Log in to Tapis');
    const empty = shallow(<TaskStatus text="Queued" />);
    expect(empty.find('.fork-status-line').exists()).toBe(false);
    expect(empty.find('.fork-status-secondary').exists()).toBe(false);
  });
});
