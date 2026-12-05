import { EventEmitter } from 'fbemitter';
import ApiFactory from '../ApiFactory';

jest.mock('SystemJS', () => ({ import: jest.fn() }), { virtual: true });
const SystemJS = require('SystemJS');

const flush = () => new Promise(resolve => setTimeout(resolve, 5));
// The response listener is removed on a timer set while a reply is handled. Under load,
// one 5 ms timer can expire before it, so wait one more round before counting listeners.
const settle = () => flush().then(flush);

const makeApi = () => {
  const events = new EventEmitter();
  return { events, api: new ApiFactory(events).create({ namespace: 'Test', endpoints: ['addButton'] }) };
};

describe('ApiFactory triggers (fork UX-10)', () => {
  beforeEach(() => SystemJS.import.mockReset());

  it('collects replies from listeners with and without dependencies', async () => {
    let resolveDep;
    SystemJS.import.mockReturnValue(new Promise(resolve => { resolveDep = resolve; }));
    const { events, api } = makeApi();
    api.addButton(() => 'sync');
    api.addButton(['slow/module.js'], (args, mod) => 'async:' + mod.name);

    const replies = [];
    api.triggerAddButton({}, r => replies.push(r));
    await flush();
    expect(replies).toEqual(['sync']);

    resolveDep({ default: { name: 'ckan' } });
    await settle();
    expect(replies).toEqual(['sync', 'async:ckan']);
    expect(events.listeners('Test::addButton::Response').length).toBe(0);
  });

  it('keeps triggers apart', async () => {
    const { api } = makeApi();
    api.addButton(args => args.id);
    const a = [], b = [];
    api.triggerAddButton({ id: 'a' }, r => a.push(r));
    api.triggerAddButton({ id: 'b' }, r => b.push(r));
    await flush();
    expect(a).toEqual(['a']);
    expect(b).toEqual(['b']);
  });

  it('stops waiting for a listener whose dependency fails to load', async () => {
    SystemJS.import.mockReturnValue(Promise.reject(new Error('404')));
    const error = jest.spyOn(console, 'error').mockImplementation(() => {});
    const { events, api } = makeApi();
    api.addButton(['missing.js'], () => 'never');

    const replies = [];
    api.triggerAddButton({}, r => replies.push(r));
    await settle();
    expect(replies).toEqual([undefined]);
    expect(events.listeners('Test::addButton::Response').length).toBe(0);
    error.mockRestore();
  });

  it('carries on past a listener that throws', async () => {
    const error = jest.spyOn(console, 'error').mockImplementation(() => {});
    const { events, api } = makeApi();
    api.addButton(() => { throw new Error('broken plugin'); });
    api.addButton(() => 'ok');

    const replies = [];
    api.triggerAddButton({}, r => replies.push(r));
    await flush();
    expect(replies).toEqual([undefined, 'ok']);
    expect(error).toHaveBeenCalled();
    expect(events.listeners('Test::addButton::Response').length).toBe(0);
    error.mockRestore();
  });

  it('does not wait when nothing listens', () => {
    const { events, api } = makeApi();
    api.triggerAddButton({}, () => {});
    expect(events.listeners('Test::addButton::Response').length).toBe(0);
  });
});
