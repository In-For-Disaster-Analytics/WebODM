import HpcAccess from '../HpcAccess';

describe('HpcAccess.friendlyMessage', () => {
  it('never says access could not be confirmed for a ready code', () => {
    ['ok', 'already_ready'].forEach(code => {
      expect(HpcAccess.friendlyMessage(code, '')).not.toMatch(/Could not confirm/i);
      expect(HpcAccess.friendlyMessage(code, '')).toMatch(/set up/);
    });
  });

  it('keeps the inconclusive wording for an unrecognised code', () => {
    expect(HpcAccess.friendlyMessage('something_new', '')).toMatch(/Could not confirm/);
  });

  it('knows which codes mean the access is ready', () => {
    expect(HpcAccess.isReadyCode('ok')).toBe(true);
    expect(HpcAccess.isReadyCode('already_ready')).toBe(true);
    expect(HpcAccess.isReadyCode('cannot_verify')).toBe(false);
    expect(HpcAccess.isReadyCode(undefined)).toBe(false);
  });
});
