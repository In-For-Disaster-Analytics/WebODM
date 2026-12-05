import React from 'react';
import { shallow } from 'enzyme';
import $ from 'jquery';
import TaskFailureAdvice from '../TaskFailureAdvice';

const task = { id: 7, project: 3, name: 'East burn scar', uuid: 'u', status: 30, last_error: 'Process exited with code 1', options: [] };

describe('<TaskFailureAdvice /> (fork UX-03, WS1.2)', () => {
  beforeEach(() => {
    window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => (obj && obj[k] !== undefined ? obj[k] : m));
    global.$ = $;
    window.$ = $;
  });
  afterEach(() => jest.restoreAllMocks());

  const mockTail = lines => jest.spyOn($, 'getJSON').mockReturnValue({
    done: cb => { cb({ lines, count: lines.length }); return { abort: () => {} }; },
    abort: () => {}
  });

  it('fetches the console tail once and shows the memory advice without the console', () => {
    const spy = mockTail(['depth maps (88%)', 'Killed', 'Child returned 137']);
    const w = shallow(<TaskFailureAdvice task={task} />);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(spy.mock.calls[0][0]).toBe('/api/projects/3/tasks/7/output/?f=json&limit=-200');
    expect(w.find('.failure-summary').text()).toMatch(/ran out of memory/);
    expect(w.find('.failure-error-text').text()).toContain('Killed');
  });

  it('passes a restart handler to the HPC access banner for a credential failure (recover-6)', () => {
    mockTail([]);
    const onRestart = jest.fn();
    const credentialTask = Object.assign({}, task, { last_error: 'SYSTEMS_MISSING_CREDENTIALS' });
    const w = shallow(<TaskFailureAdvice task={credentialTask} onRestart={onRestart} />);
    expect(w.find('HpcAccessBanner').prop('onRestart')).toBe(onRestart);
  });

  it('shows an Error details block with a Copy button and an email link', () => {
    mockTail([]);
    const w = shallow(<TaskFailureAdvice task={task} />);
    expect(w.find('.task-error-details strong').text()).toBe('Error details');
    expect(w.find('button.failure-copy').exists()).toBe(true);
    expect(w.find('a.failure-email').prop('href')).toMatch(/^mailto:dso@tacc\.utexas\.edu\?/);
  });

  it('Copy puts the summary, next step and error on the clipboard', () => {
    mockTail(['Killed']);
    const writeText = jest.fn(() => Promise.resolve());
    Object.defineProperty(global.navigator, 'clipboard', { value: { writeText }, configurable: true });
    const w = shallow(<TaskFailureAdvice task={task} />);
    w.find('button.failure-copy').simulate('click');
    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText.mock.calls[0][0]).toMatch(/Summary: .*ran out of memory[\s\S]*Error: Process exited with code 1\nKilled/);
    delete global.navigator.clipboard;
    return Promise.resolve().then(() => expect(w.state('copied')).toBe(true));
  });

  it('does not say Copied when the browser refuses the copy', () => {
    mockTail(['Killed']);
    const writeText = jest.fn(() => Promise.reject(new Error('denied')));
    Object.defineProperty(global.navigator, 'clipboard', { value: { writeText }, configurable: true });
    const realExec = document.execCommand;
    document.execCommand = jest.fn(() => false);
    const w = shallow(<TaskFailureAdvice task={task} />);
    w.find('button.failure-copy').simulate('click');
    delete global.navigator.clipboard;
    return new Promise(r => setTimeout(r, 0)).then(() => {
      expect(document.execCommand).toHaveBeenCalledWith('copy');
      expect(w.state('copied')).toBe(false);
      document.execCommand = realExec;
    });
  });

  it('shows the generic advice and the options link for a bare exit code 1', () => {
    mockTail(['nothing recognisable']);
    const w = shallow(<TaskFailureAdvice task={task} optionsDocsLink="https://docs.opendronemap.org/arguments/" />);
    expect(w.find('.failure-summary').text()).toMatch(/code 1/);
    const hrefs = w.find('.failure-links a').map(a => a.prop('href'));
    expect(hrefs[0]).toBe('https://docs.opendronemap.org/arguments/');
    // and the user guide's failure page, last
    expect(hrefs[hrefs.length - 1]).toBe('https://in-for-disaster-analytics.github.io/WEBODM_USERGUIDE/when-a-run-fails/');
  });
});
