import React from 'react';
import ReactDOM from 'ReactDOM';
import PropTypes from 'prop-types';
import $ from 'jquery';
// Fork (UX-47, nav-3): the core modal and its buttons, and the dialog's rules.
import FormDialog from 'webodm/components/FormDialog';
import { _ } from 'webodm/classes/gettext';
import { proposalReady, canConfirm, requestError, statusErrorText } from 'webodm/classes/CkanPublish';

// ── Minimal markdown renderer ─────────────────────────────────────────────────

function inlineMarkdown(text) {
    // **bold** and `code`
    const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/);
    return parts.map((part, i) => {
        if (part.startsWith('**') && part.endsWith('**'))
            return <strong key={i}>{part.slice(2, -2)}</strong>;
        if (part.startsWith('`') && part.endsWith('`'))
            return <code key={i} style={{ background: '#eee', borderRadius: 2, padding: '0 3px', fontSize: 11 }}>{part.slice(1, -1)}</code>;
        return part;
    });
}

function renderMarkdown(text) {
    const lines = (text || '').split('\n');
    const out = [];
    let listItems = [];
    let key = 0;

    const flushList = () => {
        if (!listItems.length) return;
        out.push(
            <ul key={key++} style={{ margin: '2px 0 4px 14px', padding: 0 }}>
                {listItems}
            </ul>
        );
        listItems = [];
    };

    lines.forEach(line => {
        if (/^###?\s/.test(line)) {
            flushList();
            const text = line.replace(/^###?\s/, '');
            out.push(
                <div key={key++} style={{ fontWeight: 700, fontSize: 11, color: '#666', textTransform: 'uppercase', letterSpacing: '0.05em', marginTop: 10, marginBottom: 2 }}>
                    {text}
                </div>
            );
        } else if (line.startsWith('- ')) {
            listItems.push(
                <li key={key++} style={{ fontSize: 12, lineHeight: 1.5 }}>{inlineMarkdown(line.slice(2))}</li>
            );
        } else if (line.trim() === '') {
            flushList();
            out.push(<div key={key++} style={{ height: 5 }} />);
        } else {
            flushList();
            out.push(
                <div key={key++} style={{ fontSize: 12, lineHeight: 1.5 }}>{inlineMarkdown(line)}</div>
            );
        }
    });
    flushList();
    return out;
}

const POLL_INTERVAL = 3000;

export default class CKANPublishPanel extends React.Component {
    static defaultProps = {
        task: null,
    };

    static propTypes = {
        task: PropTypes.object.isRequired,
    };

    constructor(props) {
        super(props);
        this.state = {
            panelOpen: false,
            messages: [],
            inputText: '',
            threadId: null,
            agentStatus: null,
            publishStatus: 'idle',   // idle | publishing | success | error
            publishMessage: '',      // phase message from the Celery task (polled)
            ckanUrl: props.task.ckan_url || '',
            error: '',
            loading: false,
            inputLocked: false,
            agreePublic: false,
            ready: false,            // the agent's latest reply is a finished record
        };
        this._pollTimer = null;
    }

    componentDidMount() {
        this._mounted = true;
        // A page reload during a publish: pick the running publish up again.
        this._recoverPublish();
    }

    componentWillUnmount() {
        this._mounted = false;
        this._stopPolling();
    }

    _stopPolling() {
        if (this._pollTimer) {
            clearInterval(this._pollTimer);
            this._pollTimer = null;
        }
    }

    _startPolling() {
        this._stopPolling();
        this._pollTimer = setInterval(this._pollStatus, POLL_INTERVAL);
    }

    _recoverPublish() {
        const { task } = this.props;
        $.ajax({
            type: 'GET',
            url: `/api/plugins/ckan/task/${task.id}/publish-status`,
        }).done(data => {
            if (!this._mounted || data.status !== 'publishing') return;
            this.setState({
                publishStatus: 'publishing',
                publishMessage: data.message || '',
                inputLocked: true,
            });
            this._startPolling();
        });  // no answer: the button works as usual
    }

    _pollStatus = () => {
        const { task } = this.props;
        $.ajax({
            type: 'GET',
            url: `/api/plugins/ckan/task/${task.id}/publish-status`,
        }).done(data => {
            const prevStatus = this.state.publishStatus;
            this.setState({
                publishStatus: data.status,
                publishMessage: data.message || '',
                ckanUrl: data.ckan_url || this.state.ckanUrl,
                error: data.status === 'error' ? statusErrorText(data.error) : '',
                inputLocked: data.status === 'publishing',
            });
            if (data.status === 'success') {
                this._stopPolling();
                if (prevStatus !== 'success') {
                    const text = data.message
                        ? `${_("Published successfully.")} ${data.message}`
                        : _("Published successfully.");
                    this._appendMessage('agent', text);
                }
            } else if (data.status === 'error') {
                this._stopPolling();
            }
        }).fail(() => {
            // silent — keep polling
        });
    }

    _appendMessage(role, text) {
        this.setState(prev => ({
            messages: [...prev.messages, { role, text }],
        }));
    }

    handleOpenPanel = () => {
        const { task } = this.props;
        // A publish is running (started here, or before a reload): show its progress.
        if (this.state.publishStatus === 'publishing') {
            this.setState({ panelOpen: true });
            return;
        }
        this.setState({
            panelOpen: true, loading: true, error: '', messages: [], agreePublic: false,
            ready: false, publishStatus: 'idle', inputLocked: false,
        });

        $.ajax({
            type: 'POST',
            url: `/api/plugins/ckan/task/${task.id}/chat/start`,
            contentType: 'application/json',
            data: JSON.stringify({}),
        }).done(data => {
            this.setState({
                threadId: data.thread_id,
                agentStatus: data.status,
                loading: false,
                ready: proposalReady(data.message),
            });
            this._appendMessage('agent', data.message || _("(no response)"));
        }).fail(xhr => {
            this.setState({ error: requestError(xhr), loading: false });
        });
    }

    handleSend = () => {
        const { task } = this.props;
        const { threadId, inputText } = this.state;
        if (!inputText.trim() || !threadId) return;

        const userMsg = inputText.trim();
        this._appendMessage('user', userMsg);
        this.setState({ inputText: '', loading: true, ready: false });

        $.ajax({
            type: 'POST',
            url: `/api/plugins/ckan/task/${task.id}/chat/message`,
            contentType: 'application/json',
            data: JSON.stringify({ thread_id: threadId, message: userMsg }),
        }).done(data => {
            this.setState({ agentStatus: data.status, loading: false, ready: proposalReady(data.message) });
            this._appendMessage('agent', data.message || _("(no response)"));
        }).fail(xhr => {
            this.setState({ error: requestError(xhr), loading: false });
        });
    }

    handleConfirm = () => {
        const { task } = this.props;
        const { threadId, agreePublic, ready } = this.state;
        if (!threadId || !ready) return;

        this.setState({ inputLocked: true, publishStatus: 'publishing', error: '' });

        $.ajax({
            type: 'POST',
            url: `/api/plugins/ckan/task/${task.id}/chat/confirm`,
            contentType: 'application/json',
            data: JSON.stringify({ thread_id: threadId, make_public: agreePublic }),
        }).done(() => {
            this._appendMessage('agent', _("Publishing to CKAN… this may take a minute."));
            this._startPolling();
        }).fail(xhr => {
            this.setState({ error: requestError(xhr), publishStatus: 'error', inputLocked: false });
        });
    }

    handleKeyDown = (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            this.handleSend();
        }
    }

    renderButton() {
        const { ckanUrl, publishStatus } = this.state;

        // Reload during a publish: the button shows it is still running.
        if (publishStatus === 'publishing' && !this.state.panelOpen) {
            return (
                <button className="btn btn-sm btn-secondary" onClick={this.handleOpenPanel}>
                    <i className="fa fa-circle-notch fa-spin" /> {_("Publishing to CKAN…")}
                </button>
            );
        }

        if (ckanUrl) {
            return (
                <span>
                    <a
                        href={ckanUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="btn btn-sm btn-primary"
                    >
                        <i className="fa fa-check" /> {_("Published to CKAN")} ↗
                    </a>
                    {' '}
                    <button
                        className="btn btn-sm btn-secondary"
                        onClick={this.handleOpenPanel}
                    >
                        {_("Re-publish")}
                    </button>
                </span>
            );
        }

        return (
            <button className="btn btn-sm btn-primary" onClick={this.handleOpenPanel}>
                <i className="fa fa-upload" /> {_("Publish to CKAN")}
            </button>
        );
    }

    handleClosePanel = () => {
        this.setState({ panelOpen: false });
    }

    renderPanel() {
        const { messages, inputText, publishStatus, publishMessage, ckanUrl, error, loading, inputLocked, agreePublic, ready } = this.state;
        const needsConsent = !this.props.task.public;
        const publishing = publishStatus === 'publishing';
        const confirmable = canConfirm({
            ready, loading, locked: inputLocked, publishing, needsConsent, agreed: agreePublic,
        });

        // The core modal (role="dialog", focus kept inside, Esc closes). It sits in
        // document.body, so clicks in it do not reach the task row behind it.
        const dialog = (
            <div onClick={e => e.stopPropagation()}>
                <FormDialog
                    show={true}
                    title={_("Publish to CKAN")}
                    showFooter={false}
                    onHide={this.handleClosePanel}
                    getFormData={() => ({})}
                    saveAction={() => null}
                >
                    <div className="ckan-publish-dialog" tabIndex="-1" ref={el => { this._dialogEl = el; }}>
                        <div style={styles.chatArea} ref={el => { this._chatArea = el; }} aria-live="polite">
                            {messages.map((m, i) => (
                                <div
                                    key={i}
                                    style={m.role === 'user' ? styles.userMsg : styles.agentMsg}
                                >
                                    {m.role === 'user'
                                        ? <div style={styles.msgText}>{m.text}</div>
                                        : renderMarkdown(m.text)
                                    }
                                </div>
                            ))}
                            {loading && (
                                <div style={styles.agentMsg}>
                                    <i className="fa fa-circle-notch fa-spin" /> {_("Thinking…")}
                                </div>
                            )}
                            {publishing && publishMessage && (
                                <div style={styles.phaseMsg}>
                                    <i className="fa fa-circle-notch fa-spin" /> {publishMessage}
                                </div>
                            )}
                            {publishStatus === 'success' && ckanUrl && (
                                <div style={styles.successMsg}>
                                    {_("Published")} ✓ —{' '}
                                    <a href={ckanUrl} target="_blank" rel="noopener noreferrer">
                                        {_("View on CKAN")} →
                                    </a>
                                </div>
                            )}
                            {error && (
                                <div className="alert alert-danger" role="alert" style={styles.errorMsg}>{error}</div>
                            )}
                        </div>

                        <div style={styles.inputRow}>
                            <textarea
                                style={styles.textarea}
                                value={inputText}
                                onChange={e => this.setState({ inputText: e.target.value })}
                                onKeyDown={this.handleKeyDown}
                                aria-label={_("Your reply")}
                                placeholder={ready
                                    ? _("The record is ready. Review it, then confirm below.")
                                    : _("Type a correction or press Enter to send…")}
                                disabled={inputLocked || loading || ready}
                                rows={2}
                            />
                            <button
                                type="button"
                                className="btn btn-sm btn-secondary"
                                onClick={this.handleSend}
                                disabled={inputLocked || loading || ready || !inputText.trim()}
                                style={styles.sendBtn}
                            >
                                {_("Send")}
                            </button>
                        </div>

                        <div style={styles.confirmRow}>
                            {ready && (
                                <p className="help-block">
                                    {_("To change the record, close this window and start again.")}
                                </p>
                            )}
                            {needsConsent && (
                                <label style={styles.consent}>
                                    <input
                                        type="checkbox"
                                        checked={agreePublic}
                                        onChange={e => this.setState({ agreePublic: e.target.checked })}
                                        disabled={inputLocked || publishing}
                                    />
                                    {' '}{_("Publishing makes this task public: anyone with the CKAN links can open its map and 3D view and download its outputs, without signing in.")}
                                </label>
                            )}
                            <button
                                type="button"
                                className="btn btn-sm btn-primary"
                                onClick={this.handleConfirm}
                                disabled={!confirmable}
                                title={!ready && !publishing ? _("Available when the record is ready") : undefined}
                            >
                                {publishing
                                    ? <span><i className="fa fa-circle-notch fa-spin" /> {_("Publishing…")}</span>
                                    : _("Confirm & Publish")}
                            </button>
                            {publishStatus === 'error' && (
                                <button
                                    type="button"
                                    className="btn btn-sm btn-secondary"
                                    onClick={() => this.setState({ publishStatus: 'idle', inputLocked: false, error: '' })}
                                    style={{ marginLeft: 8 }}
                                >
                                    {_("Try again")}
                                </button>
                            )}
                        </div>
                    </div>
                </FormDialog>
            </div>
        );
        return ReactDOM.createPortal(dialog, document.body);
    }

    componentDidUpdate(prevProps, prevState) {
        if (prevState.messages.length !== this.state.messages.length && this._chatArea) {
            this._chatArea.scrollTop = this._chatArea.scrollHeight;
        }
        if (this.state.panelOpen) this._keepFocusInDialog();
    }

    // A control that turns itself off (Send while the agent answers, or once the record is
    // ready) takes the keyboard focus with it, and Esc then stops closing the dialog. Put the
    // focus back on the reply field, or on the dialog itself while the field is off.
    _keepFocusInDialog() {
        const box = this._dialogEl;
        if (!box || box.contains(document.activeElement)) return;
        if (document.activeElement && document.activeElement !== document.body) return;
        const reply = box.querySelector('textarea:not([disabled])');
        (reply || box).focus();
    }

    render() {
        const { panelOpen } = this.state;

        return (
            <span style={styles.wrapper}>
                {this.renderButton()}
                {panelOpen && this.renderPanel()}
            </span>
        );
    }
}

const styles = {
    wrapper: {
        display: 'inline-block',
    },
    chatArea: {
        flex: 1,
        overflowY: 'auto',
        maxHeight: 340,
        padding: 12,
        display: 'flex',
        flexDirection: 'column',
        gap: 8,
    },
    agentMsg: {
        alignSelf: 'flex-start',
        background: '#f0f4ff',
        borderRadius: 6,
        padding: '6px 10px',
        maxWidth: '90%',
    },
    userMsg: {
        alignSelf: 'flex-end',
        background: '#e6f4ea',
        borderRadius: 6,
        padding: '6px 10px',
        maxWidth: '90%',
        textAlign: 'right',
    },
    msgText: {
        fontSize: 13,
    },
    phaseMsg: {
        alignSelf: 'flex-start',
        color: '#666',
        fontStyle: 'italic',
        fontSize: 12,
        padding: '2px 0',
    },
    successMsg: {
        color: '#2d7a2d',
        fontWeight: 'bold',
        padding: '4px 0',
    },
    errorMsg: {
        color: '#c0392b',
        padding: '4px 0',
        fontSize: 13,
    },
    inputRow: {
        display: 'flex',
        borderTop: '1px solid #eee',
        padding: 8,
        gap: 6,
    },
    textarea: {
        flex: 1,
        resize: 'none',
        border: '1px solid #ccc',
        borderRadius: 3,
        padding: '4px 8px',
        fontSize: 13,
    },
    sendBtn: {
        alignSelf: 'flex-end',
    },
    confirmRow: {
        padding: '6px 12px 10px',
        borderTop: '1px solid #eee',
    },
    consent: {
        display: 'block',
        fontWeight: 'normal',
        fontSize: 12,
        lineHeight: 1.4,
        marginBottom: 6,
    },
};
