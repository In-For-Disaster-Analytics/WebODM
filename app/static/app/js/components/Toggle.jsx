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
    label: PropTypes.string, // Fork (UX-06, A11Y-3): accessible name; makes the toggle a real, named button
    kind: PropTypes.string, // Fork (UX-06, A11Y-3): "checkbox" (aria-checked), "expand" (aria-expanded) or "" (aria-pressed)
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
    // Fork (UX-06, A11Y-3): with a label the toggle is a real <button> named by it
    if (this.props.label){
      const on = !!parent.state[prop];
      const state = this.props.kind === "checkbox" ? {role: "checkbox", "aria-checked": on} :
                    this.props.kind === "expand" ? {"aria-expanded": on} : {"aria-pressed": on};
      return (<button type="button" className={"toggle " + this.props.className} onClick={this.handleClick} aria-label={this.props.label} title={this.props.label} {...state}><i className={icon} aria-hidden="true"></i></button>);
    }
    return (<a className={"toggle " + this.props.className} href="javascript:void(0);" onClick={this.handleClick}><i className={icon} aria-hidden="true"></i></a>);
  }
}

class Checkbox extends Toggle{
    static defaultProps = {
        trueIcon: "far fa-check-square",
        falseIcon: "far fa-square",
        className: "",
        kind: "checkbox"
    }
}

class ExpandButton extends Toggle{
    static defaultProps = {
        trueIcon: "fa fa-caret-down",
        falseIcon: "fa fa-caret-right",
        className: "",
        kind: "expand"
    }
}

export {
    Toggle,
    Checkbox,
    ExpandButton
}