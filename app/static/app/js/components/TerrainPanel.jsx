import React from 'react';
import PropTypes from 'prop-types';
import $ from 'jquery';
import { _ } from '../classes/gettext';
import { terrainSummary, coverageFromEpsg, terrainExplanation, outsideCoverageMessage, plainTerrainError } from '../classes/TerrainMesh';

const POLL_MS = 3000;
const MAX_POLLS = 200;          // ten minutes, twice the default build time limit
const DEFAULT_STYLE = {opacity: 0.7, wireframe: false, offset: 0};

// Sidebar panel of the 3D view: shows the terrain under the point cloud, built by
// GET /api/projects/{p}/tasks/{t}/terrain (202 while the worker builds it), and the
// controls for how it is drawn. Drawing is left to the viewer through the callbacks.
class TerrainPanel extends React.Component{
    static propTypes = {
        task: PropTypes.object.isRequired,    // {id, project, epsg}
        onShow: PropTypes.func.isRequired,    // (doc, heights Float32Array, style); doc null = show the grid already handed over
        onHide: PropTypes.func.isRequired,
        onStyleChange: PropTypes.func.isRequired
    }

    constructor(props){
        super(props);
        this.state = {
            show: false,
            status: "idle",                   // idle | building | loading | ready | error
            detail: "",
            doc: null,
            stale: false,
            style: this.loadStyle()
        };
        this.polls = 0;
        this.timer = null;
        this.request = null;
        this.loaded = null;                   // generated_at of the grid the viewer holds
    }

    componentWillUnmount(){
        this.stop();
    }

    styleKey = () => `terrain_style_${this.props.task.id}`;

    loadStyle(){
        try{
            const saved = JSON.parse(window.localStorage.getItem(this.styleKey()) || "null");
            return Object.assign({}, DEFAULT_STYLE, saved || {});
        }catch(e){
            return Object.assign({}, DEFAULT_STYLE);
        }
    }

    saveStyle(style){
        try{
            window.localStorage.setItem(this.styleKey(), JSON.stringify(style));
        }catch(e){
            // private mode or quota: the style still applies for this visit
        }
    }

    disabledReason(){
        if (!this.props.task.epsg) return _("This task is not georeferenced, so there is no terrain to place under it.");
        return "";
    }

    // View-13: a quick check from the UTM zone. A hint, not a stop: it only knows today's
    // Texas catalog, and the server decides.
    coverageHint(){
        if (!this.props.task.epsg) return "";
        const coverage = coverageFromEpsg(this.props.task.epsg);
        return coverage.state === "outside" ? outsideCoverageMessage(coverage) : "";
    }

    terrainUrl = () => `/api/projects/${this.props.task.project}/tasks/${this.props.task.id}/terrain`;

    stop(){
        if (this.timer){
            clearTimeout(this.timer);
            this.timer = null;
        }
        if (this.request){
            this.request.abort();
            this.request = null;
        }
    }

    handleToggle = (e) => {
        const show = e.target.checked;
        this.setState({show});
        if (show){
            if (this.loaded && this.state.status === "ready"){
                this.props.onShow(null, null, this.state.style);
            }else{
                this.polls = 0;
                this.fetchTerrain();
            }
        }else{
            this.stop();
            this.props.onHide();
            if (this.state.status === "building" || this.state.status === "loading"){
                this.setState({status: "idle"});
            }
        }
    }

    fetchTerrain = () => {
        this.request = $.ajax({
            url: this.terrainUrl(),
            type: 'GET',
            dataType: 'json'
        }).done((body, textStatus, xhr) => {
            this.request = null;
            if (!this.state.show) return;
            if (xhr.status === 202){
                // A rebuild of a stale grid still lets us draw the previous one meanwhile
                if (body.previous && body.previous.status === "ready" && !this.loaded) this.loadHeights(body.previous, true);
                if (++this.polls > MAX_POLLS){
                    this.setState({status: "error", detail: _("The terrain is taking too long to build. Try again later.")});
                    return;
                }
                if (!body.previous || this.loaded) this.setState({status: "building", detail: ""});
                this.timer = setTimeout(this.fetchTerrain, POLL_MS);
            }else if (body.status === "ready"){
                this.loadHeights(body, false);
            }else{
                this.setState({status: "error", detail: plainTerrainError(body.detail)});
            }
        }).fail((xhr) => {
            this.request = null;
            if (xhr.statusText === "abort") return;
            const detail = xhr.status === 404 ?
                _("Terrain is not available for this task.") :
                _("Could not reach the server to get the terrain.");
            this.setState({status: "error", detail});
        });
    }

    loadHeights(doc, building){
        if (this.loaded === doc.generated_at){
            this.setState({status: building ? "building" : "ready", doc, stale: !!doc.stale});
            return;
        }
        this.setState({status: "loading", detail: ""});
        const xhr = new XMLHttpRequest();
        const base = `/api/projects/${this.props.task.project}/tasks/${this.props.task.id}/assets/`;
        xhr.open('GET', `${base}${doc.heights_url}?t=${encodeURIComponent(doc.generated_at || "")}`);
        xhr.responseType = 'arraybuffer';
        xhr.onload = () => {
            if (!this.state.show) return;
            if (xhr.status !== 200){
                this.setState({status: "error", detail: _("The terrain heights could not be downloaded.")});
                return;
            }
            try{
                this.props.onShow(doc, new Float32Array(xhr.response), this.state.style);
                this.loaded = doc.generated_at;
                this.setState({status: building ? "building" : "ready", doc, stale: !!doc.stale});
            }catch(e){
                this.setState({status: "error", detail: plainTerrainError(e.message)});
            }
        };
        xhr.onerror = () => this.setState({status: "error", detail: _("The terrain heights could not be downloaded.")});
        xhr.send();
    }

    updateStyle(change){
        const style = Object.assign({}, this.state.style, change);
        this.setState({style});
        this.saveStyle(style);
        this.props.onStyleChange(style);
    }

    handleOpacity = (e) => this.updateStyle({opacity: parseFloat(e.target.value)});
    handleWireframe = (e) => this.updateStyle({wireframe: e.target.checked});
    handleOffset = (e) => {
        const offset = parseFloat(e.target.value);
        if (isFinite(offset)) this.updateStyle({offset});
    }

    statusText(){
        const { status, detail, doc, stale } = this.state;
        if (status === "building") return _("Building terrain…");
        if (status === "loading") return _("Loading terrain…");
        if (status === "error") return detail;
        if (status === "ready" && doc){
            return terrainSummary(doc) + (stale ? " · " + _("out of date: an editor can open this view to rebuild it") : "");
        }
        return "";
    }

    render(){
        const reason = this.disabledReason();
        const hint = reason ? "" : this.coverageHint();
        const { show, status, style } = this.state;
        const text = this.statusText();
        return (<div className="terrain-panel">
            <p className="terrain-explain">{terrainExplanation()}</p>
            <div title={reason}>
                <label className={reason ? "text-muted" : ""}><input type="checkbox"
                    className="terrain-toggle"
                    checked={show}
                    disabled={!!reason}
                    onChange={this.handleToggle}
                /> {_("Show terrain")}</label>
            </div>
            {reason ? <div className="terrain-status terrain-reason">{reason}</div> : ""}
            {hint ? <div className="terrain-status terrain-reason terrain-hint">{hint}</div> : ""}
            {show && text ? <div className={"terrain-status" + (status === "error" ? " text-danger" : "")}>{text}</div> : ""}
            {show ? <div className="terrain-style">
                <div>
                    <span>{_("Opacity")}</span>
                    <input type="range" className="terrain-opacity" min="0.1" max="1" step="0.05"
                        value={style.opacity} onChange={this.handleOpacity} />
                </div>
                <div><label><input type="checkbox" className="terrain-wireframe"
                    checked={style.wireframe} onChange={this.handleWireframe} /> {_("Wireframe")}</label></div>
                <div>
                    <span title={_("Moves the terrain up or down, in metres, to compare it with the point cloud")}>{_("Vertical offset (m)")}</span>
                    <input type="range" className="terrain-offset-slider" min="-50" max="50" step="0.5"
                        value={Math.max(-50, Math.min(50, style.offset))} onChange={this.handleOffset} />
                    <input type="number" className="form-control input-sm terrain-offset" step="0.1"
                        value={style.offset} onChange={this.handleOffset} />
                </div>
            </div> : ""}
        </div>);
    }
}

export default TerrainPanel;
