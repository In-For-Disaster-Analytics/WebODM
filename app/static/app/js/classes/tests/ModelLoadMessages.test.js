import { loadErrorText, texturedModelFailureMessage, pointCloudFailureMessage,
         missingModelNotice, missingMapNotice, texturedModelMissingLabel } from '../ModelLoadMessages';

describe('loadErrorText', () => {
    it('turns an Error, a string or nothing into text React can render', () => {
        expect(loadErrorText(new Error('boom'))).toBe('boom');
        expect(loadErrorText('plain')).toBe('plain');
        expect(loadErrorText(undefined)).toBe('');
        expect(typeof loadErrorText({ type: 'error' })).toBe('string');
    });
});

describe('texturedModelFailureMessage', () => {
    it('says the point cloud is still available and keeps the detail', () => {
        const msg = texturedModelFailureMessage(new Error('404'));
        expect(typeof msg).toBe('string');
        expect(msg).toMatch(/point cloud is still available/);
        expect(msg).toMatch(/404/);
    });

    it('works without an error object', () => {
        expect(texturedModelFailureMessage()).not.toMatch(/\(/);
    });
});

describe('missingModelNotice', () => {
    it('explains a mesh link on a task without a textured model', () => {
        expect(missingModelNotice('mesh', { hasTexturedModel: false, hasSplats: true })).toMatch(/no textured model/);
    });

    it('explains a splats link on a task without splats', () => {
        expect(missingModelNotice('splats', { hasTexturedModel: true, hasSplats: false })).toMatch(/no splats/);
    });

    it('says nothing when the requested model exists or none was requested', () => {
        expect(missingModelNotice('mesh', { hasTexturedModel: true, hasSplats: false })).toBe('');
        expect(missingModelNotice('cloud', { hasTexturedModel: false, hasSplats: false })).toBe('');
        expect(missingModelNotice(undefined, { hasTexturedModel: false, hasSplats: false })).toBe('');
    });
});

describe('plain wording', () => {
    it('has the disabled option label and a point cloud failure message', () => {
        expect(texturedModelMissingLabel()).toBe('Textured model: not produced');
        expect(pointCloudFailureMessage()).toMatch(/point cloud could not be loaded/);
    });

    it('names both views in the map notice', () => {
        window.interpolate = (fmt, obj) => String(fmt).replace(/%\((\w+)\)s/g, (m, k) => obj[k]);
        expect(missingMapNotice('Surface', 'Orthophoto')).toBe('Surface is not available for this task, so Orthophoto is shown instead.');
    });
});
