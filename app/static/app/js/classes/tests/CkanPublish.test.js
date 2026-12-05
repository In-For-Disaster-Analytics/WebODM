import { READY_TO_CONFIRM, proposalReady, canConfirm, requestError, statusErrorText } from '../CkanPublish';
import { SUPPORT_EMAIL } from '../Support';

describe('CkanPublish', () => {
  it('is ready only when the agent says the record is ready', () => {
    expect(proposalReady(READY_TO_CONFIRM)).toBe(true);
    expect(proposalReady(READY_TO_CONFIRM + '\n')).toBe(true);
    expect(proposalReady('Which organisation should own this dataset?')).toBe(false);
    expect(proposalReady('')).toBe(false);
    expect(proposalReady(undefined)).toBe(false);
  });

  it('allows Confirm only when ready and idle', () => {
    const base = { ready: true, loading: false, locked: false, publishing: false, needsConsent: false, agreed: false };
    expect(canConfirm(base)).toBe(true);
    expect(canConfirm({ ...base, ready: false })).toBe(false);
    expect(canConfirm({ ...base, loading: true })).toBe(false);
    expect(canConfirm({ ...base, locked: true })).toBe(false);
    expect(canConfirm({ ...base, publishing: true })).toBe(false);
  });

  it('needs the consent box for a private task', () => {
    const base = { ready: true, loading: false, locked: false, publishing: false, needsConsent: true };
    expect(canConfirm({ ...base, agreed: false })).toBe(false);
    expect(canConfirm({ ...base, agreed: true })).toBe(true);
  });

  it('turns failed requests into plain messages', () => {
    expect(requestError({ status: 404 })).toMatch(/edit access/);
    expect(requestError({ status: 409, responseJSON: { error: 'This task is being published.' } })).toBe('This task is being published.');
    expect(requestError({ status: 0, statusText: 'error' })).toMatch(/Could not reach WebODM/);
    expect(requestError({ status: 500, statusText: 'Internal Server Error' })).toMatch(/Something went wrong/);
    expect(requestError({ status: 403 })).toMatch(/permission/);
    expect(requestError({ status: 401 })).toMatch(/signed out/);
    expect(requestError(undefined)).toMatch(/Could not reach WebODM/);
  });

  it('never shows a raw status text', () => {
    ['error', 'timeout', 'Internal Server Error', 'Bad Gateway'].forEach(t =>
      expect(requestError({ status: 502, statusText: t })).not.toContain(t));
  });

  it('gives a default when the status poll has no error text', () => {
    expect(statusErrorText('')).toMatch(/did not finish/);
    expect(statusErrorText(undefined)).toMatch(/did not finish/);
    expect(statusErrorText('Publishing failed.')).toBe('Publishing failed.');
  });
});

describe('Support', () => {
  it('has the one support address', () => {
    expect(SUPPORT_EMAIL).toBe('dso@tacc.utexas.edu');
  });
});
