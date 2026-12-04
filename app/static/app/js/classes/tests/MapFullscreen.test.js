import { installWrapperFullscreen } from '../MapFullscreen';

// A stand-in for L.Map with the two methods leaflet-fullscreen adds.
const fakeMap = () => {
    const map = {
        _isFullscreen: false,
        fired: [],
        isFullscreen(){ return this._isFullscreen; },
        _setFullscreen(on){ this._isFullscreen = on; },
        fire(name){ this.fired.push(name); }
    };
    return map;
};

describe('installWrapperFullscreen', () => {
    let wrapper;
    beforeEach(() => {
        wrapper = document.createElement('div');
        document.body.appendChild(wrapper);
        wrapper.requestFullscreen = jest.fn();
        document.exitFullscreen = jest.fn();
        delete document.fullscreenElement;
    });
    afterEach(() => {
        wrapper.remove();
        delete document.fullscreenElement;
    });

    it('requests fullscreen on the wrapper, not on the Leaflet container', () => {
        const map = fakeMap();
        installWrapperFullscreen(map, wrapper);
        map.toggleFullscreen();
        expect(wrapper.requestFullscreen).toHaveBeenCalledTimes(1);
    });

    it('exits fullscreen when already fullscreen', () => {
        const map = fakeMap();
        installWrapperFullscreen(map, wrapper);
        map._isFullscreen = true;
        map.toggleFullscreen();
        expect(document.exitFullscreen).toHaveBeenCalledTimes(1);
        expect(wrapper.requestFullscreen).not.toHaveBeenCalled();
    });

    it('marks the map fullscreen when the wrapper becomes the fullscreen element, and back', () => {
        const map = fakeMap();
        installWrapperFullscreen(map, wrapper);

        document.fullscreenElement = wrapper;
        map._onFullscreenChange();
        expect(map.isFullscreen()).toBe(true);
        expect(map.fired).toEqual(['fullscreenchange']);

        map._onFullscreenChange(); // no change, no event
        expect(map.fired.length).toBe(1);

        delete document.fullscreenElement;
        map._onFullscreenChange();
        expect(map.isFullscreen()).toBe(false);
        expect(map.fired.length).toBe(2);
    });

    it('ignores another element going fullscreen', () => {
        const map = fakeMap();
        installWrapperFullscreen(map, wrapper);
        document.fullscreenElement = document.createElement('div');
        map._onFullscreenChange();
        expect(map.isFullscreen()).toBe(false);
        expect(map.fired).toEqual([]);
    });

    it('falls back to a fixed-position wrapper without the Fullscreen API', () => {
        const map = fakeMap();
        installWrapperFullscreen(map, wrapper);
        delete wrapper.requestFullscreen;
        delete document.exitFullscreen;

        map.toggleFullscreen();
        expect(wrapper.classList.contains('leaflet-pseudo-fullscreen')).toBe(true);
        expect(map.isFullscreen()).toBe(true);

        map.toggleFullscreen();
        expect(wrapper.classList.contains('leaflet-pseudo-fullscreen')).toBe(false);
        expect(map.isFullscreen()).toBe(false);
    });

    it('does nothing without a map or a wrapper', () => {
        expect(() => installWrapperFullscreen(null, wrapper)).not.toThrow();
        expect(() => installWrapperFullscreen(fakeMap(), null)).not.toThrow();
    });
});
