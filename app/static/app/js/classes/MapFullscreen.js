// Fullscreen for the map page (WS1.4, view-10).
//
// The `fullscreen` core plugin uses leaflet-fullscreen, which puts only the Leaflet container
// into fullscreen. Everything the map page draws around it (Share, 3D, Snapshot, the opacity
// slider, the dialogs) sits next to the container, so fullscreen hid all of it. This replaces
// the map's fullscreen methods, on that one map instance, so the whole `.map` wrapper goes
// fullscreen instead. The plugin's button and title keep working: they only call
// `map.toggleFullscreen()` and listen for `fullscreenchange`.
//
// The replaced methods rely on `isFullscreen` and `_setFullscreen`, which leaflet-fullscreen
// adds to L.Map when the plugin loads. They are only called by that plugin's button.

const fullscreenElement = () => document.fullscreenElement || document.mozFullScreenElement ||
                                document.webkitFullscreenElement || document.msFullscreenElement;

const requestFullscreen = el => {
  if (el.requestFullscreen) return el.requestFullscreen(), true;
  if (el.mozRequestFullScreen) return el.mozRequestFullScreen(), true;
  if (el.webkitRequestFullscreen) return el.webkitRequestFullscreen(), true;
  if (el.msRequestFullscreen) return el.msRequestFullscreen(), true;
  return false;
};

const exitFullscreen = () => {
  if (document.exitFullscreen) return document.exitFullscreen(), true;
  if (document.mozCancelFullScreen) return document.mozCancelFullScreen(), true;
  if (document.webkitCancelFullScreen) return document.webkitCancelFullScreen(), true;
  if (document.msExitFullscreen) return document.msExitFullscreen(), true;
  return false;
};

export function installWrapperFullscreen(map, wrapper){
  if (!map || !wrapper) return;

  // A browser without the Fullscreen API gets a fixed-position wrapper instead.
  const setPseudo = on => {
    wrapper.classList.toggle('leaflet-pseudo-fullscreen', on);
    map._setFullscreen(on);
    map.fire('fullscreenchange');
  };

  map.toggleFullscreen = function(options){
    const pseudo = options && options.pseudoFullscreen;
    if (this.isFullscreen()){
      if (pseudo || !exitFullscreen()) setPseudo(false);
    }else{
      if (pseudo || !requestFullscreen(wrapper)) setPseudo(true);
    }
  };

  map._onFullscreenChange = function(){
    const on = fullscreenElement() === wrapper;
    if (on !== !!this._isFullscreen){
      this._setFullscreen(on);
      this.fire('fullscreenchange');
    }
  };
}
