import React from 'react';
import ReactDOM from 'react-dom';
import L from 'leaflet';
import LayersControl from '../LayersControl';

// The control renders a React button into a Leaflet container (view-3)
describe('layers control button', () => {
  const setup = () => {
    const host = document.createElement('div');
    document.body.appendChild(host);
    const control = new LayersControl({layers: [{[Symbol.for('meta')]: {name: 'x'}}]});
    control.container = host;
    control.map = {hasLayer: () => false, on: () => {}, off: () => {}};
    control.update([{[Symbol.for('meta')]: {name: 'x'}}], [], [], []);
    return {host, control};
  };

  it('is a button that reports whether the panel is open, and focus follows', () => {
    const {host, control} = setup();
    const button = host.querySelector('button.leaflet-control-layers-control-button');
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(button.getAttribute('aria-label')).toBe('Layers');
    button.click();
    expect(button.getAttribute('aria-expanded')).toBe('true');
    expect(document.activeElement.className).toMatch(/close-button/);
    host.querySelector('button.close-button').click();
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(button);
    ReactDOM.unmountComponentAtNode(host);
    document.body.removeChild(host);
  });
});
