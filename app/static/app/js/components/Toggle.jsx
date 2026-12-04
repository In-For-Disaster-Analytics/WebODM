import React from 'react';
import PropTypes from 'prop-types';
import '../css/Toggle.scss';

class Toggle extends React.Component {
  static defaultProps = {
    className: ""
  };
  static propTypes = {
    bind: PropTypes.array.isRequired, // two element array, 
                                    // with first element being the parent element 
                                    // and the second the boolean property to determine visibility
                                    // ex. [this, 'visible']
    bindLoading: PropTypes.array, // same, but for loading
    trueIcon: PropTypes.string,
    falseIcon: PropTypes.string,
    className: PropTypes.string,
    label: PropTypes.string, // Fork (UX-06, A11Y-3): accessible name; makes the link a named toggle button
  }

  constructor(props){
    super(props);
  }

  handleClick = () => {
    const [parent, prop] = this.props.bind;
    parent.setState({[prop]: !parent.state[prop]});
  }

  render(){
    const [parent, prop] = this.props.bind;
    let icon = parent.state[prop] ? this.props.trueIcon: this.props.falseIcon;
    if (Array.isArray(this.props.bindLoading)){
      const [ctx, loadingProp] = this.props.bindLoading;
      if (ctx.state[loadingProp]) icon = "fa fa-circle-notch fa-spin fa-fw toggle-lazy-load";
    }
    // Fork (UX-06, A11Y-3): with a label the link is announced as a button named by it
    const a11y = this.props.label ?
      {role: "button", "aria-label": this.props.label, "aria-pressed": !!parent.state[prop], title: this.props.label} : {};
    return (<a className={"toggle " + this.props.className} href="javascript:void(0);" onClick={this.handleClick} {...a11y}><i className={icon} aria-hidden="true"></i></a>);
  }
}

class Checkbox extends Toggle{
    static defaultProps = {
        trueIcon: "far fa-check-square",
        falseIcon: "far fa-square",
        className: ""
    }
}

class ExpandButton extends Toggle{
    static defaultProps = {
        trueIcon: "fa fa-caret-down",
        falseIcon: "fa fa-caret-right",
        className: ""
    }
}

export {
    Toggle,
    Checkbox,
    ExpandButton
}