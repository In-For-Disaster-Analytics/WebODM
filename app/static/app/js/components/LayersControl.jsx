import React from 'react';
import ReactDOM from 'ReactDOM';
import L from 'leaflet';
import PropTypes from 'prop-types';
import '../css/LayersControl.scss';
import LayersControlPanel from './LayersControlPanel';
import { _ } from '../classes/gettext';
import { containsFocus } from '../classes/PanelFocus';

class LayersControlButton extends React.Component {
  static propTypes = {
    layers: PropTypes.array.isRequired,
    overlays: PropTypes.array.isRequired,
    annotations: PropTypes.array.isRequired,
    userOverlays: PropTypes.array,
    onUserOverlayRemove: PropTypes.func,
    map: PropTypes.object.isRequired
  }

  constructor(props){
    super(props);

    this.state = {
        showPanel: false
    };
  }

  handleOpen = () => {
    this.setState({showPanel: true});
  }

  handleClose = () => {
    this.setState({showPanel: false});
  }

  // Fork (UX-06, view-3): focus goes into the panel when it opens, and back to the button when it closes
  componentDidUpdate(prevProps, prevState){
    if (this.state.showPanel && !prevState.showPanel && this.panel) this.panel.focusFirst();
    if (!this.state.showPanel && prevState.showPanel && this.restoreFocus && this.button) this.button.focus();
    this.restoreFocus = this.state.showPanel && containsFocus(this.panel && this.panel.domNode);
  }

  render(){
    const { showPanel } = this.state;

    return (<div className={showPanel ? "open" : ""}>
        {/* Fork (UX-06, view-3): a real button that says whether the panel is open */}
        <button type="button"
            title={_("Layers")}
            aria-label={_("Layers")}
            aria-expanded={showPanel}
            aria-controls="layers-control-panel"
            ref={r => this.button = r}
            onClick={this.handleOpen}
            className="leaflet-control-layers-control-button leaflet-bar-part theme-secondary"></button>
        <LayersControlPanel ref={r => this.panel = r} map={this.props.map} layers={this.props.layers} overlays={this.props.overlays} annotations={this.props.annotations} userOverlays={this.props.userOverlays} onUserOverlayRemove={this.props.onUserOverlayRemove} onClose={this.handleClose} />
    </div>);
  }
}

export default L.Control.extend({
    options: {
        position: 'topright'
    },

    onAdd: function (map) {
        this.container = L.DomUtil.create('div', 'leaflet-control-layers-control leaflet-bar leaflet-control');
        this.map = map;

        L.DomEvent.disableClickPropagation(this.container);
        this.update(this.options.layers, [], [], []);

        return this.container;
    },

    update: function(layers, overlays, annotations, userOverlays){
        ReactDOM.render(<LayersControlButton ref={r => this.layersControlButton = r} map={this.map} layers={layers} overlays={overlays} annotations={annotations} userOverlays={userOverlays || []} onUserOverlayRemove={this.options.onUserOverlayRemove} />, this.container);
    },

    openPanel: function(){
        if (this.layersControlButton) this.layersControlButton.handleOpen();
    }
});

