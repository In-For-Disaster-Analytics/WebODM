import React from 'react';
import PropTypes from 'prop-types';
import { _ } from '../classes/gettext';

// Fork (UX-20, UX-21): a dismissible notice shown over the map or the 3D view, for example
// when a link asks for a view type the task does not have.
class ViewNotice extends React.Component {
  static propTypes = {
    text: PropTypes.string
  };

  state = { closed: false };

  // A different message deserves to be seen, even if the previous one was dismissed
  componentDidUpdate(prevProps){
    if (prevProps.text !== this.props.text && this.state.closed) this.setState({closed: false});
  }

  render(){
    if (!this.props.text || this.state.closed) return null;

    return (<div className="alert alert-info alert-dismissible view-notice" role="status">
      <button type="button" className="close" title={_("Close")}
              onClick={() => this.setState({closed: true})}><span aria-hidden="true">&times;</span></button>
      {this.props.text}
    </div>);
  }
}

export default ViewNotice;
