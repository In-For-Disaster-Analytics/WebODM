import React from 'react';
import { mount } from 'enzyme';
import $ from 'jquery';

jest.mock('webodm/components/FormDialog', () => {
  const React = require('react');
  return function FormDialog(props){
    return <div className="modal form-dialog" data-title={props.title}>{props.children}</div>;
  };
}, { virtual: true });
jest.mock('leaflet', () => ({}), { virtual: true });

import EmbeddingsPanel from '../../../../../../coreplugins/embeddings/public/EmbeddingsPanel';

describe('<EmbeddingsPanel />', () => {
  let wrapper;
  beforeEach(() => {
    jest.spyOn($, 'ajax').mockImplementation(() => $.Deferred());
  });
  afterEach(() => {
    if (wrapper) wrapper.unmount();
    $.ajax.mockRestore();
  });

  it('opens in the core modal with themed buttons', () => {
    wrapper = mount(<EmbeddingsPanel task={{ id: 't1', project: 1 }} />);
    wrapper.find('button.btn-primary').first().simulate('click');
    const dialog = document.body.querySelector('.modal.form-dialog');
    expect(dialog).not.toBeNull();
    expect(dialog.getAttribute('data-title')).toBe('Embeddings');
    expect(dialog.querySelector('[role="tablist"]')).not.toBeNull();
    expect(document.body.innerHTML).not.toMatch(/btn-success|btn-warning|btn-default/);
  });
});
