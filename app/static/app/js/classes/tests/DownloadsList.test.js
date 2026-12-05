import { downloadGroups, formatSize, notProducedHint, fetchSizes, isFinished, sizeFromResponse, SIZED_ASSETS } from '../DownloadsList';

const task = {id: 'abc', project: 3, status: 40,
  available_assets: ['orthophoto.tif', 'dsm.tif', 'report.pdf', 'all.zip'],
  options: [{name: 'dsm', value: true}, {name: 'skip-report', value: false}]};

const find = (groups, asset) => [].concat(...groups.map(g => g.items)).find(i => i.asset === asset);

window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => obj[k]);
describe('downloadGroups (view-9, #41)', () => {
  it('lists produced outputs with links and sizes, and unproduced ones as not produced', () => {
    const groups = downloadGroups(task, {'orthophoto.tif': 52428800});
    const ortho = find(groups, 'orthophoto.tif');
    expect(ortho.produced).toBe(true);
    expect(ortho.url).toBe('/api/projects/3/tasks/abc/download/orthophoto.tif');
    expect(ortho.size).toBe('50.0 MB');
    const dtm = find(groups, 'dtm.tif');
    expect(dtm.produced).toBe(false);
    expect(dtm.url).toBeNull();
    expect(dtm.hint).toMatch(/dtm/);
  });

  it('groups the outputs and keeps every known output listed', () => {
    const groups = downloadGroups(task);
    expect(groups.map(g => g.id)).toEqual(['maps', 'models', 'data', 'all']);
    expect(find(groups, 'textured_model.glb').produced).toBe(false);
    expect(find(groups, 'splats.rad').hint).toMatch(/dashboard/);
  });

  it('hides what it is told to hide', () => {
    expect(find(downloadGroups(task, {}, ['all.zip']), 'all.zip')).toBeUndefined();
  });
});

describe('notProducedHint', () => {
  it('says which option to change, using the task options when it can', () => {
    expect(notProducedHint('dsm.tif', {options: []})).toMatch(/surface model/);
    expect(notProducedHint('dsm.tif', {options: [{name: 'dsm', value: true}]})).toBe('');
    expect(notProducedHint('report.pdf', {options: [{name: 'skip-report', value: true}]})).toMatch(/skip-report/);
    expect(notProducedHint('textured_model.zip', {})).toMatch(/split-merge/);
    expect(notProducedHint('cameras.json', {})).toBe('');
  });
});

describe('formatSize', () => {
  it('uses readable units and nothing for unknown sizes', () => {
    expect(formatSize(512)).toBe('512 B');
    expect(formatSize(1536)).toBe('1.5 KB');
    expect(formatSize(5 * 1024 * 1024 * 1024)).toBe('5.0 GB');
    expect(formatSize(NaN)).toBe('');
    expect(formatSize(undefined)).toBe('');
  });
});

describe('fetchSizes', () => {
  const ranged = total => ({ok: true, status: 206, headers: {get: h => h === 'Content-Range' ? 'bytes 0-0/' + total : '1'}});

  it('reads the total from a one-byte range read and skips failures', async () => {
    const calls = [];
    const fake = (url, opts) => {
      calls.push([url, opts]);
      if (url.indexOf('dsm') !== -1) return Promise.reject(new Error('down'));
      return Promise.resolve(ranged(2048));
    };
    const sizes = await fetchSizes(task, ['orthophoto.tif', 'dsm.tif'], fake);
    expect(sizes).toEqual({'orthophoto.tif': 2048});
    expect(calls.every(c => c[1].method === 'GET' && c[1].headers.Range === 'bytes=0-0')).toBe(true);
  });

  it('never asks for a ZIP, which the server builds on every request', async () => {
    const calls = [];
    const fake = url => { calls.push(url); return Promise.resolve(ranged(10)); };
    const sizes = await fetchSizes(task, ['all.zip', 'orthophoto_tiles.zip', 'textured_model.zip', 'report.pdf'], fake);
    expect(calls).toEqual(['/api/projects/3/tasks/abc/download/report.pdf']);
    expect(sizes).toEqual({'report.pdf': 10});
    SIZED_ASSETS.forEach(a => expect(a).not.toMatch(/\.zip$/));
  });

  it('falls back to Content-Length when the range is ignored', () => {
    expect(sizeFromResponse({ok: true, status: 200, headers: {get: () => '512'}})).toBe(512);
    expect(sizeFromResponse({ok: false, status: 404, headers: {get: () => '512'}})).toBeNaN();
    expect(sizeFromResponse({ok: true, status: 206, headers: {get: () => 'bytes 0-0/*'}})).toBeNaN();
  });

  it('returns nothing when fetch is unavailable', async () => {
    expect(await fetchSizes(task, ['dsm.tif'], null)).toEqual({});
  });
});

describe('isFinished', () => {
  it('is true for a completed task and when the status is unknown', () => {
    expect(isFinished({status: 40})).toBe(true);
    expect(isFinished({})).toBe(true);
    expect(isFinished({status: 20})).toBe(false);
  });
});
