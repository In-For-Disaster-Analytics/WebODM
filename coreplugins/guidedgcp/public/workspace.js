(function () {
    'use strict';

    var root = document.getElementById('guided-gcp');
    if (!root) return;

    var taskId = root.getAttribute('data-task-id');
    var apiBase = '/api/plugins/guidedgcp/task/' + encodeURIComponent(taskId) + '/';
    var $ = function (id) { return document.getElementById(id); };
    var ui = {
        notice: $('gcp-notice'), unsaved: $('gcp-unsaved'), csvToggle: $('gcp-csv-toggle'), csvPanel: $('gcp-csv-panel'), subtitle: $('gcp-subtitle'), mode: $('gcp-mode'),
        crs: $('gcp-crs'), csvCrs: $('gcp-csv-crs'), verticalDatum: $('gcp-vertical-datum'), zUnits: $('gcp-z-units'),
        id: $('gcp-point-id'), x: $('gcp-x'), y: $('gcp-y'),
        z: $('gcp-z'), role: $('gcp-role'), source: $('gcp-source'),
        heightRow: $('gcp-height-row'), sampleHeight: $('gcp-sample-height'), heightHint: $('gcp-height-hint'),
        heightChoice: $('gcp-height-choice'), fillHeights: $('gcp-fill-heights'),
        sourceDetail: $('gcp-source-detail'), addPoint: $('gcp-add-point'),
        points: $('gcp-point-list'), pointCount: $('gcp-point-count'),
        observationCount: $('gcp-observation-count'), candidates: $('gcp-candidates'),
        candidateReason: $('gcp-candidate-reason'), fileSummary: $('gcp-file-summary'), imageQuery: $('gcp-image-query'),
        csv: $('gcp-csv'), preview: $('gcp-survey-preview'), map: $('gcp-map'),
        mapTiles: $('gcp-map-tiles'), mapOrthophoto: $('gcp-map-orthophoto'), mapMarkers: $('gcp-map-markers'),
        mapStatus: $('gcp-map-status'), mapAttribution: $('gcp-map-attribution'), basemap: $('gcp-basemap'),
        orthoRow: $('gcp-ortho-row'), orthoToggle: $('gcp-ortho-toggle'),
        approxRow: $('gcp-approx-confirm-row'), approxConfirm: $('gcp-approx-confirm'),
        submitPanel: $('gcp-submit-panel'), applyResult: $('gcp-apply-result'),
        computeConfirm: $('gcp-compute-confirm'),
        viewFilter: $('gcp-view-filter'), viewPanel: $('gcp-view-panel'), viewImages: $('gcp-view-images'),
        viewCount: $('gcp-view-count'), viewReason: $('gcp-view-reason'), mapFootprints: $('gcp-map-footprints'),
        viewer: $('gcp-viewer'), viewerTitle: $('gcp-viewer-title'), viewerStatus: $('gcp-viewer-status'),
        viewerIndex: $('gcp-viewer-index'), viewerZoom: $('gcp-viewer-zoom'), viewerViewport: $('gcp-viewer-viewport'),
        viewerStage: $('gcp-viewer-stage'), viewerBase: $('gcp-viewer-base'), viewerHires: $('gcp-viewer-hires'),
        viewerMarks: $('gcp-viewer-marks'), viewerRemove: $('gcp-viewer-remove'), viewerHint: $('gcp-viewer-hint'),
        viewerAccept: $('gcp-viewer-accept'), viewerReject: $('gcp-viewer-reject'),
        linkPanel: $('gcp-link-panel'), heightsStep: $('gcp-heights-step'), heightsText: $('gcp-heights-text'),
        fillHeightsStep: $('gcp-fill-heights-step')
    };
    var state = {
        task: null, images: [], draft: { crs: 'EPSG:4326', vertical_datum: 'unknown', z_units: 'unknown', points: [] }, revision: null,
        selected: -1, candidates: [], manualMatches: [], dirty: false,
        surveyRows: [], surveyErrors: [], surveyFilename: '', surveyPage: 0,
        appliedTaskId: null, mapReady: false, hasDsm: false, hasTerrain: false, hasOrthophoto: false, showOrthophoto: false,
        mapCenter: { lon: -97.74, lat: 30.28 }, mapZoom: 17,
        drag: null,
        footprints: [], footprintSource: 'gps', filterToView: false, inView: [], hoverImage: null,
        cardLimit: 24, estimate: null, showSimilar: false, canFillHeights: false,
        viewer: { open: false, returnFocus: null, filename: null, list: [], allDone: false, scale: 1, tx: 0, ty: 0, fit: 1, drag: null, dragMark: null, hiresToken: 0, hiresTimer: null }
    };
    var SVG = 'http://www.w3.org/2000/svg';
    // The viewer must not live inside the page's content column: WebODM's navigation
    // forms a higher stacking context, so it would draw on top of a nested overlay.
    document.body.appendChild(ui.viewer);
    // The page hands over the basemap list (settings) and translated strings (strings.py).
    var config = (function () {
        try { return JSON.parse($('gcp-config').textContent) || {}; } catch (ignore) { return {}; }
    }());
    var text = config.text || {};
    function t(english) { return text[english] || english; }
    var basemaps = {};
    (config.basemaps || []).forEach(function (basemap) {
        basemaps[basemap.id] = {
            name: basemap.name,
            attribution: basemap.attribution || '',
            attributionUrl: basemap.attribution_url || '',
            tile: function (z, x, y) { return basemap.tile_url.replace('{z}', z).replace('{x}', x).replace('{y}', y); }
        };
    });

    function cookie(name) {
        var found = document.cookie.split('; ').filter(function (part) { return part.indexOf(name + '=') === 0; })[0];
        return found ? decodeURIComponent(found.substring(name.length + 1)) : '';
    }

    // A short sentence for the status line. A JSON error keeps its own text; an HTML page or
    // a very long body (a server error page) is replaced, so the user never sees raw markup.
    function plainMessage(body, response) {
        var message = body;
        try {
            var parsed = JSON.parse(body);
            message = parsed.detail || parsed.error || parsed.message || JSON.stringify(parsed);
        } catch (ignore) { /* not JSON */ }
        message = typeof message === 'string' ? message.trim() : JSON.stringify(message);
        if (!message || /^</.test(message) || message.length > 300) {
            return t('The server could not complete that request.') + ' (HTTP ' + response.status + ')';
        }
        return message;
    }

    function api(path, options) {
        options = options || {};
        options.credentials = 'same-origin';
        options.headers = options.headers || {};
        var csrf = cookie('csrftoken');
        if (csrf) options.headers['X-CSRFToken'] = csrf;
        if (options.body && !(options.body instanceof FormData)) options.headers['Content-Type'] = 'application/json';
        return fetch(apiBase + path, options).then(function (response) {
            if (!response.ok) return response.text().then(function (body) {
                throw new Error(plainMessage(body, response));
            });
            return response.json();
        });
    }

    // The status line sits in the Save / Apply bar, next to the buttons that cause it.
    // `link` ({ href, label }) adds a link after the message.
    function showNotice(message, kind, link) {
        ui.notice.textContent = message;
        if (link) {
            ui.notice.appendChild(document.createTextNode(' '));
            var anchor = document.createElement('a');
            anchor.href = link.href;
            anchor.textContent = link.label;
            ui.notice.appendChild(anchor);
        }
        ui.notice.className = 'gcp-notice' + (kind ? ' ' + kind : '');
        ui.notice.hidden = false;
    }

    function syncUnsaved() {
        ui.unsaved.hidden = !state.dirty;
    }

    function fail(error) {
        showNotice(error && error.message ? error.message : String(error), 'error');
    }

    function element(tag, className, content) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (content !== undefined) node.textContent = content;
        return node;
    }

    function finite(value) {
        return typeof value === 'number' && isFinite(value);
    }

    function numericInput(input, required) {
        var raw = input.value.trim();
        if (!raw && !required) return null;
        var number = Number(raw);
        if (!raw || !finite(number)) throw new Error('Enter valid finite coordinates.');
        return number;
    }

    function gpsOf(image) {
        var gps = image.gps;
        if (!gps) return null;
        var lon = Number(gps.lon !== undefined ? gps.lon : gps.longitude);
        var lat = Number(gps.lat !== undefined ? gps.lat : gps.latitude);
        return finite(lon) && finite(lat) ? { lon: lon, lat: lat } : null;
    }

    function currentPoint() { return state.draft.points[state.selected] || null; }

    function setDirty() {
        state.dirty = true;
        syncUnsaved();
        state.appliedTaskId = null;
        ui.submitPanel.hidden = true;
    }

    function newName() {
        var used = {};
        state.draft.points.forEach(function (point) { used[point.id] = true; });
        var number = 1;
        while (used['GCP-' + number]) number += 1;
        return 'GCP-' + number;
    }

    function resetForm() {
        state.selected = -1;
        ui.id.value = newName();
        ui.x.value = '';
        ui.y.value = '';
        ui.z.value = '';
        ui.role.value = 'gcp';
        ui.source.value = 'manual';
        ui.sourceDetail.value = '';
        ui.addPoint.textContent = 'Add point';
        ui.sampleHeight.disabled = true;
        ui.heightChoice.hidden = true;
        ui.heightHint.textContent = 'Select a control point to look up its height.';
        renderPoints();
        renderCandidates();
    }

    function selectPoint(index) {
        if (index < 0 || index >= state.draft.points.length) return;
        state.selected = index;
        var point = currentPoint();
        ui.id.value = point.id || '';
        ui.x.value = point.x;
        ui.y.value = point.y;
        ui.z.value = point.z === null || point.z === undefined ? '' : point.z;
        ui.role.value = point.role || 'gcp';
        ui.source.value = point.source || 'manual';
        ui.sourceDetail.value = point.source_detail || '';
        ui.addPoint.textContent = 'Update point';
        ui.sampleHeight.disabled = point.role === 'checkpoint';
        ui.heightChoice.hidden = true;
        ui.heightHint.textContent = point.role === 'checkpoint'
            ? 'Checkpoints need independently measured heights, so they can’t be filled from terrain or this task.'
            : point.height_source ? 'Height from ' + point.height_source + '.'
            : 'Looks up the ground height at this point: Texas Terrain lidar when it covers the point, otherwise this task’s own surface model.';
        renderPoints();
        if (state.draft.crs.toUpperCase() === 'EPSG:4326' && finite(Number(point.x)) && finite(Number(point.y))) {
            state.mapCenter = { lon: Number(point.x), lat: Number(point.y) };
            renderMap();
        } else renderMapMarkers();
        requestCandidates();
    }

    function addOrUpdatePoint() {
        try {
            var id = ui.id.value.trim();
            var source = ui.source.value;
            var detail = ui.sourceDetail.value.trim();
            var role = ui.role.value;
            if (!id || !/^[A-Za-z0-9_-]{1,64}$/.test(id)) throw new Error('Point names may contain letters, numbers, underscores and hyphens.');
            if (!detail) throw new Error('Name the coordinate source and, if elevation is provided, its vertical datum.');
            if (role === 'checkpoint' && source !== 'survey') throw new Error('Only independently surveyed points can be checkpoints.');
            if (state.draft.points.some(function (point, index) { return point.id === id && index !== state.selected; })) throw new Error('Point names must be unique.');
            var existing = currentPoint();
            var point = {
                id: id, x: numericInput(ui.x, true), y: numericInput(ui.y, true),
                z: numericInput(ui.z, false), source: source, source_detail: detail,
                role: role, observations: existing ? existing.observations || [] : [],
                rejected: existing ? existing.rejected || [] : []
            };
            if (existing && existing.height_source && point.z !== null && Number(existing.z) === point.z) point.height_source = existing.height_source;
            if (point.z !== null && (ui.verticalDatum.value === 'unknown' || ui.zUnits.value === 'unknown')) throw new Error('Choose an elevation datum and units for points with Z.');
            if (state.selected >= 0) state.draft.points[state.selected] = point;
            else { state.draft.points.push(point); state.selected = state.draft.points.length - 1; }
            setDirty();
            selectPoint(state.selected);
            showNotice('Point updated. Save the draft when ready.');
        } catch (error) { fail(error); }
    }

    function renderPoints() {
        ui.points.replaceChildren();
        ui.pointCount.textContent = String(state.draft.points.length);
        state.draft.points.forEach(function (point, index) {
            var row = element('li', 'gcp-point' + (index === state.selected ? ' selected' : ''));
            var select = element('button', 'gcp-point-select', point.id);
            select.type = 'button';
            select.title = 'Select ' + point.id;
            select.addEventListener('click', function () { selectPoint(index); });
            var info = element('small', '', (point.role === 'checkpoint' ? 'Checkpoint' : point.source === 'map' ? 'Map-picked' : point.source !== 'survey' ? 'Approximate' : 'Surveyed') + ' · ' + markSummary(point) + (point.z === null || point.z === undefined ? ' · no elevation' : ''));
            info.title = 'Your marks are spots you clicked. Accepted proposals are guesses you approved. Both go into the GCP file.';
            var remove = element('button', 'gcp-point-remove', '×');
            remove.type = 'button';
            remove.title = 'Remove ' + point.id;
            remove.addEventListener('click', function () {
                if (!window.confirm('Remove ' + point.id + ' and its image marks?')) return;
                state.draft.points.splice(index, 1);
                setDirty();
                resetForm();
                renderMapMarkers();
            });
            row.appendChild(select);
            row.appendChild(info);
            row.appendChild(remove);
            ui.points.appendChild(row);
        });
        var approximate = state.draft.points.some(function (point) { return point.source !== 'survey'; });
        ui.approxRow.hidden = !approximate;
        if (!approximate) ui.approxConfirm.checked = false;
        var selected = currentPoint();
        ui.observationCount.textContent = selected ? markSummary(selected) : 'Choose a point';
        renderFileSummary();
    }

    function markSummary(point) {
        var marks = point.observations || [];
        var accepted = marks.filter(function (item) { return item.source === 'accepted'; }).length;
        var text = marks.length + (marks.length === 1 ? ' photo' : ' photos');
        if (!marks.length) return text;
        return text + ' (' + (marks.length - accepted) + ' marked by you' + (accepted ? ', ' + accepted + ' accepted' : '') + ')';
    }

    function hasHeight(point) { return !(point.z === null || point.z === undefined || point.z === ''); }

    // Points that will be in the GCP file (they have a mark) but have no height. ODX gets
    // an unknown height for them. The fix that lets ODX cope with that (nodeodm-ls6 PR #11)
    // is merged, but no processing run has confirmed it yet, so the safe path is to fill
    // heights before applying.
    function pointsMissingHeight() {
        return state.draft.points.filter(function (point) { return (point.observations || []).length && !hasHeight(point); });
    }

    function renderFileSummary() {
        var points = state.draft.points.filter(function (point) { return (point.observations || []).length; });
        var marks = points.reduce(function (sum, point) { return sum + point.observations.length; }, 0);
        renderHeightsStep();
        if (!points.length) { ui.fileSummary.textContent = 'Nothing to export yet: a point is only included once it is marked in at least one photo.'; return; }
        var summary = 'The GCP file will contain ' + points.length + (points.length === 1 ? ' point' : ' points') + ' with ' + marks + ' photo marks in total.';
        if (points.length < 5) summary += ' Five or more points spread across the whole area give the most reliable result.';
        ui.fileSummary.textContent = summary;
    }

    function renderHeightsStep() {
        var missing = pointsMissingHeight();
        ui.heightsStep.hidden = !missing.length;
        if (!missing.length) return;
        var fillable = missing.filter(function (point) { return point.role !== 'checkpoint'; }).length;
        var sentence = missing.length + (missing.length === 1 ? ' point has' : ' points have') + ' no height yet. ';
        if (fillable && state.canFillHeights) sentence += 'Press Fill missing heights before you apply: the height is looked up from terrain data or this task’s surface model.';
        else if (fillable) sentence += 'This task has no height source, so type each height in by hand (Elevation) before you apply.';
        if (fillable < missing.length) sentence += ' Checkpoints need a height you measured yourself, so type it in.';
        ui.heightsText.textContent = sentence;
        ui.fillHeightsStep.hidden = !(fillable && state.canFillHeights);
    }

    function manualMatches() {
        var query = ui.imageQuery.value.trim().toLowerCase();
        state.manualMatches = query ? state.images.filter(function (image) { return image.filename.toLowerCase().indexOf(query) >= 0; }).slice(0, 20).map(function (image) { return { filename: image.filename, mode: 'manual' }; }) : [];
        renderCandidates();
    }

    function requestCandidates(keep) {
        var point = currentPoint();
        if (!keep) { state.candidates = []; state.estimate = null; state.cardLimit = 24; }
        renderCandidates();
        if (!point) return;
        ui.candidateReason.textContent = 'Finding likely images…';
        var requestPoint = Object.assign({}, point, { crs: state.draft.crs });
        api('candidates', { method: 'POST', body: JSON.stringify({ point: requestPoint, crs: state.draft.crs }) }).then(function (result) {
            if (point !== currentPoint()) return;
            state.candidates = result.candidates || [];
            state.estimate = result.estimate || null;
            var reason = result.reason || (state.candidates.length ? 'Suggestions need your confirmation.' : 'No projected images found. Search for an image by filename.');
            if (state.estimate && state.estimate.method === 'triangulated' && finite(state.estimate.residual_px)) {
                reason += ' · largest mark disagreement ' + state.estimate.residual_px.toFixed(1) + ' px' + (state.estimate.residual_px > 10 ? ' (check your marks)' : '');
            }
            ui.candidateReason.textContent = reason;
            renderCandidates();
            renderViewImages();
            renderViewer();
        }).catch(fail);
    }

    function imageFor(filename) {
        return state.images.find(function (image) { return image.filename === filename; });
    }

    function observe(filename, x, y) {
        var point = currentPoint();
        var image = imageFor(filename);
        if (!point || !image || !finite(x) || !finite(y)) return;
        if (x < 0 || y < 0 || x >= image.width || y >= image.height) { showNotice('The mark is outside this image.', 'warning'); return; }
        var observations = point.observations || (point.observations = []);
        var previous = observations.find(function (item) { return item.filename === filename; });
        var mark = { filename: filename, x: Number(x.toFixed(2)), y: Number(y.toFixed(2)), source: 'manual' };
        if (previous) { previous.x = mark.x; previous.y = mark.y; previous.source = 'manual'; }
        else observations.push(mark);
        setRejected(point, filename, false);
        setDirty();
        renderPoints();
        renderCandidates();
        renderViewImages();
        renderViewer();
        var count = observations.filter(function (item) { return item.source !== 'accepted'; }).length;
        showNotice('Marked ' + filename + '. ' + (count === 1
            ? 'With one mark, the plugin only knows the point lies somewhere along a line in each other photo. Proposals sit on that line and are rough. Mark the point in a second photo, taken from a clearly different angle, to make them precise.'
            : 'Proposed marks in the other photos are now worked out from your ' + count + ' marks. Accept the ones that sit on the right spot, and drag or remove the rest.'));
        requestCandidates(true);
    }

    function crosshair(wrapper, xPercent, yPercent) {
        var marker = element('span', 'gcp-crosshair');
        marker.style.left = (100 * xPercent) + '%';
        marker.style.top = (100 * yPercent) + '%';
        wrapper.appendChild(marker);
    }

    // Card crops are cached and fetched a few at a time: every accept or remove re-renders
    // the cards, and refetching all of them used to exceed the server's crop rate limit.
    var cropCache = new Map(), cropQueue = [], cropActive = 0;
    var CROP_CONCURRENCY = 4, CROP_CACHE_SIZE = 150, CROP_GRID = 32;

    function loadCrop(image, x, y) {
        // Snap the centre to a grid so small changes in a prediction reuse the same crop.
        var qx = Math.min(image.width - 1, Math.max(0, Math.round(x / CROP_GRID) * CROP_GRID));
        var qy = Math.min(image.height - 1, Math.max(0, Math.round(y / CROP_GRID) * CROP_GRID));
        var key = image.filename + '|' + qx + '|' + qy;
        var hit = cropCache.get(key);
        if (hit) { cropCache.delete(key); cropCache.set(key, hit); return hit; }
        var url = apiBase + 'crop/' + encodeURIComponent(image.filename) + '?x=' + qx + '&y=' + qy + '&size=500';
        var promise = new Promise(function (resolve, reject) {
            cropQueue.push({ url: url, resolve: resolve, reject: reject, tries: 0 });
            pumpCrops();
        });
        cropCache.set(key, promise);
        promise.catch(function () { if (cropCache.get(key) === promise) cropCache.delete(key); });
        while (cropCache.size > CROP_CACHE_SIZE) {
            var oldest = cropCache.keys().next().value, evicted = cropCache.get(oldest);
            cropCache.delete(oldest);
            evicted.then(function (crop) { URL.revokeObjectURL(crop.url); }, function () {});
        }
        return promise;
    }

    function pumpCrops() {
        while (cropActive < CROP_CONCURRENCY && cropQueue.length) {
            cropActive += 1;
            runCrop(cropQueue.shift());
        }
    }

    function runCrop(job) {
        fetch(job.url, { credentials: 'same-origin' }).then(function (response) {
            if (response.status === 429 && job.tries < 4) {
                var wait = Number(response.headers.get('Retry-After')) || 2 * Math.pow(2, job.tries);
                job.tries += 1;
                setTimeout(function () { cropQueue.unshift(job); pumpCrops(); }, Math.min(30, wait) * 1000);
                return;
            }
            if (!response.ok) throw new Error('Could not load crop');
            return response.blob().then(function (blob) {
                job.resolve({ url: URL.createObjectURL(blob), left: Number(response.headers.get('X-GCP-Left')), top: Number(response.headers.get('X-GCP-Top')), width: Number(response.headers.get('X-GCP-Width')), height: Number(response.headers.get('X-GCP-Height')) });
            });
        }).catch(job.reject).then(function () { cropActive -= 1; pumpCrops(); });
    }

    function cropPreview(wrapper, candidate, image, observation) {
        var x = observation ? observation.x : candidate.x;
        var y = observation ? observation.y : candidate.y;
        if (!finite(x) || !finite(y)) return;
        loadCrop(image, x, y).then(function (crop) {
            if (!document.body.contains(wrapper) || !finite(crop.left) || !finite(crop.top) || !finite(crop.width) || !finite(crop.height) || crop.width <= 0 || crop.height <= 0) return;
            var picture = element('img');
            picture.src = crop.url;
            picture.alt = 'Crop from ' + image.filename + '. Click to confirm or correct the mark.';
            var stage = element('div', 'gcp-image-stage');
            stage.appendChild(picture);
            wrapper.replaceChildren(stage);
            var pointX = (x - crop.left) / crop.width;
            var pointY = (y - crop.top) / crop.height;
            if (candidate.segment && !observation) segmentOverlay(stage, candidate.segment, crop.left, crop.top, crop.width, crop.height);
            if (pointX >= 0 && pointX <= 1 && pointY >= 0 && pointY <= 1) crosshair(stage, pointX, pointY);
            picture.addEventListener('click', function (event) {
                var rect = picture.getBoundingClientRect();
                observe(image.filename, crop.left + (event.clientX - rect.left) / rect.width * crop.width, crop.top + (event.clientY - rect.top) / rect.height * crop.height);
            });
        }).catch(function () { if (document.body.contains(wrapper)) wrapper.textContent = 'Crop unavailable. Use the full image.'; });
    }

    function shortName(filename) {
        var match = /_(\d+)_[^_]*$/.exec(filename);
        return match ? '#' + match[1] : filename;
    }

    // Which candidates to show, in review order: images found by search, then images
    // still to decide (one per distinct viewpoint unless similar views are shown), then
    // images already marked. Removed proposals are hidden.
    function candidateList(point) {
        var seen = {}, manual = [], open = [], done = [];
        var progress = { total: 0, decided: 0, hiddenSimilar: 0 };
        state.manualMatches.forEach(function (candidate) {
            if (candidate && candidate.filename && !seen[candidate.filename] && imageFor(candidate.filename)) { seen[candidate.filename] = true; manual.push(candidate); }
        });
        state.candidates.forEach(function (candidate) {
            if (!candidate || !candidate.filename || seen[candidate.filename] || !imageFor(candidate.filename)) return;
            seen[candidate.filename] = true;
            var observed = !!observationFor(candidate.filename);
            var removed = !observed && isRejected(point, candidate.filename);
            var similar = !!candidate.similar_to;
            if (!similar || state.showSimilar) {
                progress.total += 1;
                if (observed || removed) progress.decided += 1;
            }
            if (observed) done.push(candidate);
            else if (removed) return;
            else if (similar && !state.showSimilar) progress.hiddenSimilar += 1;
            else open.push(candidate);
        });
        (point.observations || []).forEach(function (mark) {
            if (!seen[mark.filename] && imageFor(mark.filename)) { seen[mark.filename] = true; done.push({ filename: mark.filename, mode: 'confirmed' }); }
        });
        return { entries: manual.concat(open, done), progress: progress };
    }

    function renderCandidates() {
        ui.candidates.replaceChildren();
        var point = currentPoint();
        if (!point) { ui.candidateReason.textContent = 'Select a point to find likely overlapping images.'; return; }
        var listing = candidateList(point), entries = listing.entries, progress = listing.progress;
        var pending = proposals();
        var removedCount = (point.rejected || []).length;
        if (progress.total || pending.length || removedCount) {
            var bar = element('div', 'gcp-proposal-bar');
            if (progress.total) {
                var done = element('strong', 'gcp-progress', 'Decided ' + progress.decided + ' of ' + progress.total + (state.showSimilar ? ' photos' : ' distinct views'));
                done.title = 'A photo is decided once it has a mark or you removed its proposal. A distinct view is one photo per group of photos taken from almost the same position.';
                bar.appendChild(done);
            }
            if (pending.length) {
                var all = element('button', 'btn btn-success btn-sm', 'Accept all ' + pending.length + ' proposed marks');
                all.type = 'button';
                all.title = 'Accepts every proposed mark, including those in hidden similar views. Afterwards, check a few and remove any that are wrong.';
                all.addEventListener('click', acceptAllProposals);
                bar.appendChild(all);
            }
            if (progress.hiddenSimilar || state.showSimilar) {
                var similar = element('button', 'btn btn-link btn-sm', state.showSimilar ? 'Show distinct views only' : 'Show ' + progress.hiddenSimilar + ' similar views');
                similar.type = 'button';
                similar.addEventListener('click', function () { state.showSimilar = !state.showSimilar; renderCandidates(); });
                bar.appendChild(similar);
            }
            if (removedCount) {
                var restore = element('button', 'btn btn-link btn-sm', 'Restore ' + removedCount + ' removed');
                restore.title = 'Show proposals again for the photos where you removed them';
                restore.type = 'button';
                restore.addEventListener('click', function () { point.rejected = []; setDirty(); refreshMarks(); });
                bar.appendChild(restore);
            }
            if (pending.length) {
                bar.appendChild(element('span', 'gcp-help', state.estimate && state.estimate.method === 'triangulated'
                    ? 'Proposals are worked out from your own marks. Photos taken from almost the same position are grouped as similar views. Check a few distinct views, then accept all, and remove any that land on the wrong feature.'
                    : 'With only one mark, proposals are rough. Mark the point in a second photo, taken from a clearly different angle, to make them precise.'));
            }
            ui.candidates.appendChild(bar);
        }
        entries.slice(0, state.cardLimit).forEach(function (candidate) {
            var image = imageFor(candidate.filename);
            var observation = (point.observations || []).find(function (item) { return item.filename === image.filename; });
            var card = element('article', 'gcp-candidate');
            var head = element('div', 'gcp-candidate-head');
            var heading = element('strong', '', image.filename);
            heading.title = image.filename;
            head.appendChild(heading);
            var proposal = proposalFor(image.filename);
            card.classList.toggle('proposed', !!proposal);
            card.classList.toggle('accepted', !!(observation && observation.source === 'accepted'));
            var label = observation ? (observation.source === 'accepted' ? 'Accepted proposal' : 'Your mark') : proposal ? 'Proposed · not saved yet' : 'No mark yet';
            if (candidate.similar_to) label += ' · same view as ' + shortName(candidate.similar_to);
            else if (candidate.similar) label += ' · +' + candidate.similar + (candidate.similar === 1 ? ' similar photo' : ' similar photos');
            head.appendChild(element('span', '', label));
            card.appendChild(head);
            if (observation) card.appendChild(element('p', 'gcp-observed', 'Mark: ' + observation.x + ', ' + observation.y));
            if (finite(candidate.x) && finite(candidate.y)) {
                var crop = element('div', 'gcp-image-wrap', 'Loading crop…');
                card.appendChild(crop);
                cropPreview(crop, candidate, image, observation);
            }
            var full = element('div', 'gcp-image-wrap gcp-zoomable');
            full.title = 'Open the zoomable viewer';
            var fullStage = element('div', 'gcp-image-stage');
            var picture = element('img');
            picture.loading = 'lazy';
            picture.src = '/api/projects/' + encodeURIComponent(state.task.project) + '/tasks/' + encodeURIComponent(taskId) + '/images/thumbnail/' + encodeURIComponent(image.filename) + '?size=1000';
            picture.alt = 'Full image ' + image.filename + '. Click to open the zoomable viewer.';
            fullStage.appendChild(picture);
            full.appendChild(fullStage);
            var mark = observation || candidate;
            if (finite(mark.x) && finite(mark.y) && image.width && image.height) crosshair(fullStage, mark.x / image.width, mark.y / image.height);
            if (candidate.segment && image.width && image.height) segmentOverlay(fullStage, candidate.segment, 0, 0, image.width, image.height);
            picture.addEventListener('click', function () { openViewer(image.filename, entries.map(function (e) { return e.filename; })); });
            card.appendChild(full);
            var actions = element('div', 'gcp-candidate-actions');
            var zoom = element('button', 'btn btn-primary btn-xs', 'Zoom to mark');
            zoom.type = 'button';
            zoom.addEventListener('click', function () { openViewer(image.filename, entries.map(function (e) { return e.filename; }), true); });
            actions.appendChild(zoom);
            actions.appendChild(element('span', 'gcp-help', 'Click the crop to mark quickly, or zoom for detail.'));
            if (proposal) {
                var accept = element('button', 'btn btn-success btn-xs', 'Accept');
                accept.type = 'button';
                accept.addEventListener('click', function () { acceptProposal(image.filename); });
                actions.insertBefore(accept, actions.firstChild);
                var reject = element('button', 'btn btn-default btn-xs', 'Remove');
                reject.type = 'button';
                reject.addEventListener('click', function () { removeProposal(image.filename); });
                actions.insertBefore(reject, accept.nextSibling);
            }
            if (observation) {
                var skip = element('button', 'btn btn-default btn-xs', 'Remove mark');
                skip.type = 'button';
                skip.addEventListener('click', function () { removeMark(image.filename); });
                actions.appendChild(skip);
            }
            card.appendChild(actions);
            ui.candidates.appendChild(card);
        });
        if (entries.length > state.cardLimit) {
            var more = element('button', 'btn btn-default', 'Show ' + Math.min(24, entries.length - state.cardLimit) + ' more of ' + (entries.length - state.cardLimit) + ' remaining images');
            more.type = 'button';
            more.addEventListener('click', function () { state.cardLimit += 24; renderCandidates(); });
            ui.candidates.appendChild(more);
        }
        if (!entries.length) ui.candidates.appendChild(element('p', 'gcp-help', 'No images shown. Search a filename to add one manually.'));
    }

    function world(lon, lat, zoom) {
        var size = 256 * Math.pow(2, zoom);
        var clipped = Math.max(-85.0511, Math.min(85.0511, lat));
        var radians = clipped * Math.PI / 180;
        return { x: (lon + 180) / 360 * size, y: (1 - Math.log(Math.tan(radians) + 1 / Math.cos(radians)) / Math.PI) / 2 * size };
    }

    function lonLat(x, y, zoom) {
        var size = 256 * Math.pow(2, zoom);
        var lon = x / size * 360 - 180;
        var n = Math.PI * (1 - 2 * y / size);
        return { lon: lon, lat: Math.atan(Math.sinh(n)) * 180 / Math.PI };
    }

    function renderMapMarkers() {
        ui.mapMarkers.replaceChildren();
        var width = ui.map.clientWidth, height = ui.map.clientHeight;
        var center = world(state.mapCenter.lon, state.mapCenter.lat, state.mapZoom);
        function marker(position, cls, title, label) {
            var at = world(position.lon, position.lat, state.mapZoom);
            var px = at.x - center.x + width / 2, py = at.y - center.y + height / 2;
            if (px < 0 || py < 0 || px >= width || py >= height) return;
            var node = element('div', 'gcp-map-marker ' + cls);
            node.style.left = px + 'px'; node.style.top = py + 'px'; node.title = title;
            if (label) node.appendChild(element('span', 'gcp-map-marker-label', label));
            ui.mapMarkers.appendChild(node);
        }
        // Camera positions only appear with the map-view filter: hundreds of dots would
        // otherwise cover the ground the user is trying to pick on.
        if (state.filterToView) state.inView.forEach(function (footprint) {
            var image = imageFor(footprint.filename);
            var gps = image ? gpsOf(image) : null;
            if (!gps && footprint.center) gps = { lon: footprint.center[0], lat: footprint.center[1] };
            if (gps) marker(gps, 'image', footprint.filename);
        });
        if (state.draft.crs.toUpperCase() === 'EPSG:4326') state.draft.points.forEach(function (point, index) {
            marker({ lon: Number(point.x), lat: Number(point.y) }, 'point' + (index === state.selected ? ' active' : ''), point.id, point.id);
        });
    }

    var MAX_TILE_ZOOM = 19;  // basemaps run out of imagery above this; deeper zoom scales tiles up

    function placeTiles(layer, z, buildUrl, onLoad, onError) {
        var width = ui.map.clientWidth, height = ui.map.clientHeight;
        var tileZ = Math.max(0, Math.min(MAX_TILE_ZOOM, Math.round(z)));
        var size = 256 * Math.pow(2, z - tileZ), max = Math.pow(2, tileZ);
        var center = world(state.mapCenter.lon, state.mapCenter.lat, z);
        var left = center.x - width / 2, top = center.y - height / 2;
        var keep = {};
        Array.prototype.forEach.call(layer.children, function (tile) { keep[tile.dataset.key] = tile; });
        var used = {};
        for (var ty = Math.floor(top / size); ty <= Math.floor((top + height) / size); ty += 1) {
            if (ty < 0 || ty >= max) continue;
            for (var tx = Math.floor(left / size); tx <= Math.floor((left + width) / size); tx += 1) {
                var wrapped = ((tx % max) + max) % max;
                var key = tileZ + '/' + tx + '/' + ty;
                var tile = keep[key];
                if (!tile) {
                    tile = element('img');
                    tile.alt = '';
                    tile.draggable = false;
                    tile.dataset.key = key;
                    if (onLoad) tile.addEventListener('load', onLoad);
                    if (onError) tile.addEventListener('error', onError);
                    tile.src = buildUrl(tileZ, wrapped, ty);
                    layer.appendChild(tile);
                }
                tile.style.left = (tx * size - left) + 'px';
                tile.style.top = (ty * size - top) + 'px';
                tile.style.width = tile.style.height = (size + 0.5) + 'px';
                used[key] = true;
            }
        }
        // Keep the previous zoom level's tiles underneath until the new ones load.
        Array.prototype.forEach.call(Array.prototype.slice.call(layer.children), function (tile) {
            if (used[tile.dataset.key]) return;
            if (tile.dataset.key.split('/')[0] !== String(tileZ)) {
                tile.style.zIndex = '-1';
                if (!tile.dataset.stale) { tile.dataset.stale = '1'; setTimeout(function () { tile.remove(); }, 1200); }
            } else tile.remove();
        });
    }

    var mapFrame = null;
    function renderMap() {
        if (mapFrame) return;
        mapFrame = requestAnimationFrame(function () { mapFrame = null; renderMapNow(); });
    }

    function renderMapNow() {
        var provider = basemaps[ui.basemap.value];
        if (ui.mapTiles.dataset.provider !== ui.basemap.value) { ui.mapTiles.replaceChildren(); ui.mapTiles.dataset.provider = ui.basemap.value; state.mapReady = false; }
        ui.mapOrthophoto.hidden = !state.showOrthophoto;
        if (!state.mapReady) ui.mapStatus.textContent = t('Loading external tiles…');
        ui.mapAttribution.replaceChildren();
        if (provider.attributionUrl) {
            var credit = element('a', '', provider.attribution);
            credit.href = provider.attributionUrl;
            credit.target = '_blank';
            credit.rel = 'noopener noreferrer';
            ui.mapAttribution.appendChild(credit);
        } else ui.mapAttribution.appendChild(document.createTextNode(provider.attribution));
        ui.mapAttribution.appendChild(document.createTextNode(' ' + t('Map positions are approximate.')));
        placeTiles(ui.mapTiles, state.mapZoom, provider.tile, function () {
            if (state.mapReady) return;
            state.mapReady = true;
            ui.mapStatus.textContent = provider.name + ' · scroll to zoom, click to add an approximate point';
        });
        if (state.showOrthophoto && state.task) {
            placeTiles(ui.mapOrthophoto, state.mapZoom, function (z, x, y) {
                return '/api/projects/' + encodeURIComponent(state.task.project) + '/tasks/' + encodeURIComponent(taskId) + '/orthophoto/tiles/' + z + '/' + x + '/' + y + '.png';
            }, null, function () { this.style.visibility = 'hidden'; });
        } else ui.mapOrthophoto.replaceChildren();
        renderMapMarkers();
        renderViewImages();
    }

    function mapPoint(event) {
        if (state.showOrthophoto) { showNotice('Hide the task orthophoto before picking a coordinate from the external basemap.', 'warning'); return; }
        if (!state.mapReady) { showNotice('External map tiles have not loaded. Enter coordinates from a named source instead.', 'warning'); return; }
        if (state.draft.crs.toUpperCase() !== 'EPSG:4326') { showNotice('Map picking requires EPSG:4326. Use the coordinate form for this CRS.', 'warning'); return; }
        var rect = ui.map.getBoundingClientRect();
        var center = world(state.mapCenter.lon, state.mapCenter.lat, state.mapZoom);
        var at = lonLat(center.x + event.clientX - rect.left - rect.width / 2, center.y + event.clientY - rect.top - rect.height / 2, state.mapZoom);
        state.draft.points.push({ id: newName(), x: Number(at.lon.toFixed(8)), y: Number(at.lat.toFixed(8)), z: null, source: 'map', source_detail: basemaps[ui.basemap.value].name + ' (capture date unknown)', role: 'gcp', observations: [] });
        setDirty(); selectPoint(state.draft.points.length - 1); renderMapMarkers();
        showNotice('Approximate point added from ' + basemaps[ui.basemap.value].name + '. Confirm its position and mark it in images.', 'warning');
    }

    function startMapDrag(event) {
        state.drag = { x: event.clientX, y: event.clientY, original: world(state.mapCenter.lon, state.mapCenter.lat, state.mapZoom), moved: false };
        ui.map.setPointerCapture(event.pointerId);
    }

    function moveMapDrag(event) {
        if (!state.drag) return;
        var dx = event.clientX - state.drag.x, dy = event.clientY - state.drag.y;
        if (Math.abs(dx) + Math.abs(dy) > 6) state.drag.moved = true;
        if (state.drag.moved) {
            state.mapCenter = lonLat(state.drag.original.x - dx, state.drag.original.y - dy, state.mapZoom);
            renderMap();
        }
    }

    function endMapDrag(event) {
        if (!state.drag) return;
        var moved = state.drag.moved;
        state.drag = null;
        if (!moved) mapPoint(event);
    }

    function previewSurvey() {
        var file = ui.csv.files[0];
        if (!file) { showNotice('Choose a CSV file first.', 'warning'); return; }
        var data = new FormData();
        data.append('file', file);
        data.append('crs', ui.csvCrs.value.trim());
        var mapping = {};
        ['id', 'x', 'y', 'z', 'role'].forEach(function (key) {
            var value = $('gcp-csv-map-' + key).value.trim().toLowerCase();
            if (value) mapping[key] = value;
        });
        if (Object.keys(mapping).length) data.append('mapping', JSON.stringify(mapping));
        ui.preview.hidden = false;
        ui.preview.textContent = 'Checking CSV…';
        api('survey-preview', { method: 'POST', body: data }).then(function (result) {
            state.surveyRows = result.rows || [];
            state.surveyErrors = result.errors || [];
            state.surveyFilename = file.name;
            state.surveyPage = 0;
            renderSurveyPreview();
        }).catch(function (error) { ui.preview.textContent = ''; fail(error); });
    }

    function heightDatumConflict() {
        var others = state.draft.points.some(function (point) { return point.z !== null && point.z !== undefined && point.z !== ''; });
        return others && (state.draft.vertical_datum !== 'ellipsoidal' || state.draft.z_units !== 'm');
    }

    function setPointHeight(point, z, result) {
        point.z = Number(z);
        point.height_source = result.source_detail;
        state.draft.vertical_datum = ui.verticalDatum.value = result.datum;
        state.draft.z_units = ui.zUnits.value = result.units;
        setDirty();
    }

    function lookupHeight(point) {
        return api('height', { method: 'POST', body: JSON.stringify({ point: { x: point.x, y: point.y, crs: state.draft.crs } }) });
    }

    function edgeText(result) {
        return 'The ground around this point varies by ' + result.spread.toFixed(1) + ' m (' + result.low.toFixed(2) + ' to ' + result.high.toFixed(2) + ' m), so it is probably on a roof edge or wall. Choose the height of the surface you clicked, or move the point onto a flat area.';
    }

    function sampleHeight() {
        var point = currentPoint();
        if (!point) { showNotice('Select a point first.', 'warning'); return; }
        if (point.role === 'checkpoint') { showNotice('A checkpoint height must be measured independently of this task.', 'warning'); return; }
        if (heightDatumConflict()) { showNotice('Other points have heights in a different datum or units. Filled heights are ellipsoidal metres; clear the other heights or enter this one by hand.', 'warning'); return; }
        ui.sampleHeight.disabled = true;
        ui.heightChoice.hidden = true;
        ui.heightHint.textContent = 'Looking up the height…';
        lookupHeight(point).then(function (result) {
            ui.sampleHeight.disabled = false;
            if (point !== currentPoint()) return;
            setPointHeight(point, result.z, result);
            ui.z.value = point.z;
            var text = point.id + ': ' + result.z.toFixed(2) + ' m (ellipsoidal) from ' + result.source_detail + '. ' + result.warning;
            if (result.fallback_reason) text += ' Terrain was not used: ' + result.fallback_reason + '.';
            ui.heightHint.textContent = text;
            ui.heightChoice.replaceChildren();
            if (result.edge) {
                ui.heightHint.textContent = text + ' ' + edgeText(result);
                [['Use roof / top', result.high], ['Use ground / bottom', result.low], ['Keep centre', result.z]].forEach(function (choice) {
                    var button = element('button', 'btn btn-default btn-xs', choice[0] + ' (' + choice[1].toFixed(2) + ' m)');
                    button.type = 'button';
                    button.addEventListener('click', function () {
                        setPointHeight(point, choice[1], result);
                        ui.z.value = point.z;
                        ui.heightChoice.hidden = true;
                        renderPoints();
                        showNotice(point.id + ' height set to ' + choice[1].toFixed(2) + ' m. Save the draft when ready.');
                    });
                    ui.heightChoice.appendChild(button);
                });
                ui.heightChoice.hidden = false;
            }
            renderPoints();
            showNotice(result.edge ? point.id + ' is on an edge: choose which height to use.' : 'Height filled for ' + point.id + '. Save the draft when ready.', result.edge ? 'warning' : undefined);
        }).catch(function (error) { ui.sampleHeight.disabled = false; ui.heightHint.textContent = ''; fail(error); });
    }

    function fillMissingHeights() {
        var missing = state.draft.points.filter(function (point) { return point.role !== 'checkpoint' && (point.z === null || point.z === undefined || point.z === ''); });
        if (!missing.length) { showNotice('Every control point already has a height.'); return; }
        if (heightDatumConflict()) { showNotice('Some points have heights in a different datum or units. Filled heights are ellipsoidal metres; clear those heights first.', 'warning'); return; }
        ui.fillHeights.disabled = ui.fillHeightsStep.disabled = true;
        var filled = [], edges = [], failed = [];
        missing.reduce(function (chain, point) {
            return chain.then(function () {
                return lookupHeight(point).then(function (result) {
                    setPointHeight(point, result.z, result);
                    filled.push(point.id);
                    if (result.edge) edges.push(point.id + ' (' + result.low.toFixed(1) + ' to ' + result.high.toFixed(1) + ' m)');
                }).catch(function (error) { failed.push(point.id + ': ' + (error.message || error)); });
            });
        }, Promise.resolve()).then(function () {
            ui.fillHeights.disabled = ui.fillHeightsStep.disabled = false;
            renderPoints();
            if (currentPoint()) selectPoint(state.selected);
            var text = 'Filled ' + filled.length + ' of ' + missing.length + ' heights.';
            if (edges.length) text += ' On an edge, so check them one by one with Fill height: ' + edges.join(', ') + '.';
            if (failed.length) text += ' No height for ' + failed.join('; ') + '.';
            showNotice(text + ' Save the draft when ready.', edges.length || failed.length ? 'warning' : undefined);
        });
    }

    function renderSurveyPreview() {
        ui.preview.replaceChildren();
        if (state.surveyErrors.length) {
            var list = element('ul', 'gcp-survey-errors');
            state.surveyErrors.slice(0, 20).forEach(function (error) { list.appendChild(element('li', '', typeof error === 'string' ? error : 'Row ' + error.row + ': ' + error.error)); });
            ui.preview.appendChild(list);
        }
        if (!state.surveyRows.length) { ui.preview.appendChild(element('p', 'gcp-help', 'No valid rows to add.')); return; }
        var start = state.surveyPage * 100;
        var end = Math.min(state.surveyRows.length, start + 100);
        ui.preview.appendChild(element('p', 'gcp-help', 'Rows ' + (start + 1) + '–' + end + ' of ' + state.surveyRows.length));
        var table = element('table');
        var head = element('tr');
        ['Use', 'Point', 'X', 'Y', 'Z', 'Role'].forEach(function (label) { head.appendChild(element('th', '', label)); });
        table.appendChild(head);
        state.surveyRows.slice(start, end).forEach(function (point, index) {
            var row = element('tr');
            var choose = element('input'); choose.type = 'checkbox'; choose.checked = true; choose.dataset.index = String(start + index);
            var first = element('td'); first.appendChild(choose); row.appendChild(first);
            [point.id, point.x, point.y, point.z === null || point.z === undefined ? 'unknown' : point.z, point.role || 'gcp'].forEach(function (value) { row.appendChild(element('td', '', String(value))); });
            table.appendChild(row);
        });
        ui.preview.appendChild(table);
        var pager = element('div', 'gcp-action-row');
        if (state.surveyPage > 0) {
            var previous = element('button', 'btn btn-default btn-xs', 'Previous 100'); previous.type = 'button';
            previous.addEventListener('click', function () { state.surveyPage -= 1; renderSurveyPreview(); });
            pager.appendChild(previous);
        }
        if (end < state.surveyRows.length) {
            var next = element('button', 'btn btn-default btn-xs', 'Next 100'); next.type = 'button';
            next.addEventListener('click', function () { state.surveyPage += 1; renderSurveyPreview(); });
            pager.appendChild(next);
        }
        ui.preview.appendChild(pager);
        var accept = element('button', 'btn btn-primary btn-sm', 'Add selected rows'); accept.type = 'button';
        accept.addEventListener('click', function () {
            var csvCrs = ui.csvCrs.value.trim();
            if (!csvCrs) { showNotice('Enter the CSV horizontal CRS.', 'warning'); return; }
            if (state.draft.points.length && state.draft.crs !== csvCrs) { showNotice('The CSV CRS differs from the current draft. Import into a separate draft or use matching coordinates.', 'warning'); return; }
            var chosen = Array.prototype.slice.call(ui.preview.querySelectorAll('input[type=checkbox]:checked')).map(function (input) { return state.surveyRows[Number(input.dataset.index)]; });
            if (chosen.some(function (point) { return point.z !== null && point.z !== undefined && point.z !== ''; }) && (ui.verticalDatum.value === 'unknown' || ui.zUnits.value === 'unknown')) {
                showNotice('Choose the survey elevation datum and units before adding rows with Z.', 'warning'); return;
            }
            var names = {};
            state.draft.points.forEach(function (point) { names[point.id] = true; });
            var duplicates = chosen.filter(function (point) { return names[point.id]; });
            if (duplicates.length) { showNotice('The draft already has point ' + duplicates[0].id + '. Rename or remove it before importing.', 'warning'); return; }
            chosen.forEach(function (point) {
                state.draft.points.push({ id: point.id, x: Number(point.x), y: Number(point.y), z: point.z === undefined ? null : point.z, source: 'survey', source_detail: point.source_detail || state.surveyFilename, role: point.role || 'gcp', observations: point.observations || [] });
            });
            if (chosen.length) { state.draft.crs = csvCrs; ui.crs.value = csvCrs; }
            setDirty(); renderPoints(); renderMapMarkers();
            if (end < state.surveyRows.length) { state.surveyPage += 1; renderSurveyPreview(); }
            else ui.preview.hidden = true;
            showNotice(chosen.length + ' surveyed points added to the draft. Save when ready.');
        });
        ui.preview.appendChild(accept);
    }

    function saveDraft() {
        state.draft.crs = ui.crs.value.trim();
        state.draft.vertical_datum = ui.verticalDatum.value;
        state.draft.z_units = ui.zUnits.value;
        if (!state.draft.crs) { showNotice('Enter a horizontal CRS.', 'warning'); return Promise.reject(new Error('Missing CRS')); }
        return api('draft', { method: 'PUT', body: JSON.stringify({ revision: state.revision, crs: state.draft.crs, vertical_datum: state.draft.vertical_datum, z_units: state.draft.z_units, points: state.draft.points }) }).then(function (result) {
            state.revision = result.revision;
            state.draft = result.draft || state.draft;
            state.dirty = false;
            syncUnsaved();
            renderPoints(); renderMapMarkers();
            showNotice('Draft saved. You can export or apply it.');
            return result;
        }).catch(function (error) { fail(error); throw error; });
    }

    function requireSaved() {
        if (state.dirty || state.revision === null || state.revision === undefined) { showNotice('Save the current draft first.', 'warning'); return false; }
        if (!state.draft.points.length) { showNotice('Add a point first.', 'warning'); return false; }
        return true;
    }

    function exportFile() {
        if (!requireSaved()) return;
        var headers = { 'Content-Type': 'application/json' };
        var csrf = cookie('csrftoken'); if (csrf) headers['X-CSRFToken'] = csrf;
        fetch(apiBase + 'export', { method: 'POST', credentials: 'same-origin', headers: headers, body: JSON.stringify({ revision: state.revision }) }).then(function (response) {
            if (!response.ok) return response.text().then(function (body) { throw new Error(plainMessage(body, response)); });
            return response.blob();
        }).then(function (blob) {
            var link = element('a');
            var url = URL.createObjectURL(blob);
            link.href = url; link.download = 'gcp_list.txt';
            document.body.appendChild(link); link.click(); link.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
            showNotice('GCP file downloaded. No task inputs changed.');
        }).catch(fail);
    }

    // The dashboard opens a project with a task expanded from these two parameters.
    function taskLink(id) {
        return '/dashboard/?project_task_open=' + encodeURIComponent(state.task.project) + '&project_task_expanded=' + encodeURIComponent(id);
    }

    function applyDraft(reapply) {
        if (!requireSaved()) return;
        var approximate = state.draft.points.some(function (point) { return point.source !== 'survey'; });
        if (approximate && !ui.approxConfirm.checked) { showNotice('Confirm the approximate-coordinate warning before applying.', 'warning'); ui.approxRow.scrollIntoView({ block: 'center' }); return; }
        var unheighted = pointsMissingHeight().length;
        if (unheighted && !window.confirm(unheighted + (unheighted === 1 ? ' point has' : ' points have') + ' no height. Processing may fail on points without a height, so fill them in first (Fill missing heights). Apply anyway?')) return;
        if (!window.confirm(reapply ? t('Apply this GCP file to a new copy of the task? The failed copy stays where it is. This does not start processing.') : 'Apply this GCP file to a task? This does not start processing.')) return;
        var body = { revision: state.revision, acknowledge_approximate: approximate };
        if (reapply) body.reapply = true;
        api('apply', { method: 'POST', body: JSON.stringify(body) }).then(function (result) {
            state.appliedTaskId = result.task_id;
            ui.submitPanel.hidden = result.submittable === false;
            ui.computeConfirm.checked = false;
            ui.applyResult.textContent = state.appliedTaskId === taskId ? 'The GCP file is now on this task. Processing has not started.' : 'A new task was created with the same photos and the GCP file added. It has not been processed yet, and the original task and its results are unchanged. To check it, open the new task in this project.';
            var copyLink = state.appliedTaskId !== taskId && state.task ? { href: taskLink(state.appliedTaskId), label: t('Open the new task') } : null;
            showNotice(result.submittable === false ? 'This draft was already applied to a task that has been submitted. Open it from the dashboard to follow its progress.' : 'GCP file applied. Nothing is processing yet: press Submit when you are ready.', '', copyLink);
            refreshLinks();
        }).catch(fail);
    }

    function submitTask() {
        if (!state.appliedTaskId) { showNotice('Apply a saved draft first.', 'warning'); return; }
        if (!ui.computeConfirm.checked) { showNotice('Confirm the processing cost first.', 'warning'); return; }
        if (!window.confirm('Submit this task for processing now?')) return;
        var url = '/api/projects/' + encodeURIComponent(state.task.project) + '/tasks/' + encodeURIComponent(state.appliedTaskId) + '/commit/';
        var csrf = cookie('csrftoken');
        fetch(url, { method: 'POST', credentials: 'same-origin', headers: csrf ? { 'X-CSRFToken': csrf } : {} }).then(function (response) {
            if (!response.ok) return response.text().then(function (body) { throw new Error(plainMessage(body, response)); });
            return response.json();
        }).then(function () {
            ui.submitPanel.hidden = true;
            showNotice('Processing submitted. Open the task from the dashboard to monitor it.');
        }).catch(fail);
    }

    // ---- Where this draft came from, and where it went (gcp-4) ------------------------

    var STATUS_NAMES = { 10: 'Queued', 20: 'Running', 30: 'Failed', 40: 'Completed', 50: 'Canceled' };

    function statusLabel(task) {
        if (task.pending_action) return t('Working');
        if (task.status === null || task.status === undefined) return task.partial ? t('Not submitted yet') : t('Working');
        return t(STATUS_NAMES[task.status] || 'Working');
    }

    function linkTo(href, label) {
        var anchor = element('a', '', label);
        anchor.href = href;
        return anchor;
    }

    function renderLinks(result) {
        var panel = ui.linkPanel;
        panel.replaceChildren();
        var source = result.source_task, applied = result.applied_task;
        if (applied && applied.id === taskId) applied = null;  // applied in place: nothing separate to follow
        if (source) {
            var fromSource = element('p', '', t('This task is a copy that Guided GCPs made. The points and marks you drew live on the source task:') + ' ');
            fromSource.appendChild(linkTo('/plugins/guidedgcp/task/' + encodeURIComponent(source.id) + '/', source.name || t('Source task')));
            panel.appendChild(fromSource);
        }
        if (applied) {
            var line = element('p', '', t('The GCP file was applied to a copy:') + ' ');
            line.appendChild(element('strong', '', applied.name || applied.id));
            line.appendChild(document.createTextNode(' · ' + statusLabel(applied)));
            panel.appendChild(line);
            var actions = element('div', 'gcp-action-row');
            if (applied.status === 40 && !applied.partial) actions.appendChild(linkTo('/map/project/' + encodeURIComponent(applied.project) + '/task/' + encodeURIComponent(applied.id) + '/', t('View its map')));
            actions.appendChild(linkTo('/dashboard/', t('Open the dashboard')));
            if ((applied.status === 30 || applied.status === 50) && !applied.pending_action) {
                var again = element('button', 'btn btn-default btn-sm', t('Apply again (new copy)'));
                again.type = 'button';
                again.addEventListener('click', function () { applyDraft(true); });
                actions.appendChild(again);
                // A copy that never reached the processing node has nothing to restart
                if (applied.ran_on_node) {
                    var restart = element('button', 'btn btn-default btn-sm', t('Restart that task'));
                    restart.type = 'button';
                    restart.addEventListener('click', function () { restartApplied(applied); });
                    actions.appendChild(restart);
                }
            }
            panel.appendChild(actions);
        }
        panel.className = 'gcp-notice gcp-link-panel' + (applied && applied.status === 30 ? ' error' : applied && applied.status === 50 ? ' warning' : '');
        panel.hidden = !(source || applied);
    }

    function restartApplied(applied) {
        if (!window.confirm(t('Restart the applied copy now? It uses compute time.'))) return;
        var url = '/api/projects/' + encodeURIComponent(applied.project) + '/tasks/' + encodeURIComponent(applied.id) + '/restart/';
        var csrf = cookie('csrftoken');
        fetch(url, { method: 'POST', credentials: 'same-origin', headers: csrf ? { 'X-CSRFToken': csrf } : {} }).then(function (response) {
            if (!response.ok) return response.text().then(function (body) { throw new Error(plainMessage(body, response)); });
            showNotice(t('Applied copy restarted. Check its progress on the dashboard.'));
            refreshLinks();
        }).catch(fail);
    }

    function refreshLinks() {
        api('state').then(renderLinks).catch(function () { /* the panel keeps what it shows */ });
    }

    // ---- Line a single mark implies in another image -------------------------------

    function segmentOverlay(stage, segment, left, top, width, height) {
        var svg = document.createElementNS(SVG, 'svg');
        svg.setAttribute('class', 'gcp-segment');
        svg.setAttribute('viewBox', left + ' ' + top + ' ' + width + ' ' + height);
        svg.setAttribute('preserveAspectRatio', 'none');
        var line = document.createElementNS(SVG, 'polyline');
        line.setAttribute('points', segment.map(function (p) { return p[0] + ',' + p[1]; }).join(' '));
        svg.appendChild(line);
        stage.appendChild(svg);
    }

    function isRejected(point, filename) {
        return !!(point && point.rejected && point.rejected.indexOf(filename) >= 0);
    }

    function setRejected(point, filename, removed) {
        var list = point.rejected || (point.rejected = []);
        var at = list.indexOf(filename);
        if (removed && at < 0) list.push(filename);
        if (!removed && at >= 0) list.splice(at, 1);
    }

    function isDecided(filename) {
        return !!observationFor(filename) || isRejected(currentPoint(), filename);
    }

    function proposalFor(filename) {
        var point = currentPoint();
        if (!point || observationFor(filename) || isRejected(point, filename)) return null;
        var candidate = candidateFor(filename);
        return candidate && candidate.mode === 'projection' && finite(candidate.x) && finite(candidate.y) ? candidate : null;
    }

    function proposals() {
        return state.candidates.filter(function (candidate) { return imageFor(candidate.filename) && proposalFor(candidate.filename); });
    }

    function refreshMarks() {
        renderPoints(); renderCandidates(); renderViewImages(); renderViewer();
    }

    function acceptProposal(filename) {
        var point = currentPoint(), proposal = proposalFor(filename);
        if (!point || !proposal) return;
        (point.observations || (point.observations = [])).push({ filename: filename, x: Number(proposal.x.toFixed(2)), y: Number(proposal.y.toFixed(2)), source: 'accepted' });
        setDirty();
        refreshMarks();
    }

    function acceptAllProposals() {
        var point = currentPoint(), list = proposals();
        if (!point || !list.length) return;
        if (state.estimate && state.estimate.method !== 'triangulated' && !window.confirm('These proposals come from a single mark and can be tens of pixels off. Accept all ' + list.length + ' anyway? Marking a second image first makes them precise.')) return;
        list.forEach(function (proposal) {
            (point.observations || (point.observations = [])).push({ filename: proposal.filename, x: Number(proposal.x.toFixed(2)), y: Number(proposal.y.toFixed(2)), source: 'accepted' });
        });
        setDirty();
        refreshMarks();
        showNotice('Accepted ' + list.length + ' proposed marks. Review them and remove any that are wrong before saving.');
    }

    function removeProposal(filename) {
        var point = currentPoint();
        if (!point) return;
        setRejected(point, filename, true);
        setDirty();
        refreshMarks();
    }

    function removeMark(filename) {
        var point = currentPoint();
        if (!point) return;
        var removed = (point.observations || []).find(function (item) { return item.filename === filename; });
        point.observations = (point.observations || []).filter(function (item) { return item.filename !== filename; });
        // A removed accepted proposal should not immediately be proposed again.
        if (removed && removed.source === 'accepted') setRejected(point, filename, true);
        setDirty();
        refreshMarks();
        if (removed && removed.source !== 'accepted') requestCandidates(true);
    }

    function candidateFor(filename) {
        return state.candidates.find(function (item) { return item.filename === filename; }) || null;
    }

    function observationFor(filename) {
        var point = currentPoint();
        return point ? (point.observations || []).find(function (item) { return item.filename === filename; }) || null : null;
    }

    // ---- Image footprints and the map-view filter -----------------------------------

    function loadFootprints() {
        api('footprints').then(function (result) {
            state.footprints = result.footprints || [];
            state.footprintSource = result.source || 'gps';
            renderMapMarkers();
            renderViewImages();
        }).catch(function () { state.footprints = []; });
    }

    function mapBounds() {
        var width = ui.map.clientWidth, height = ui.map.clientHeight;
        var center = world(state.mapCenter.lon, state.mapCenter.lat, state.mapZoom);
        var nw = lonLat(center.x - width / 2, center.y - height / 2, state.mapZoom);
        var se = lonLat(center.x + width / 2, center.y + height / 2, state.mapZoom);
        return { west: nw.lon, east: se.lon, north: nw.lat, south: se.lat };
    }

    function insideBox(p, box) { return p[0] >= box.west && p[0] <= box.east && p[1] >= box.south && p[1] <= box.north; }

    function insidePolygon(p, polygon) {
        var inside = false;
        for (var i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
            var a = polygon[i], b = polygon[j];
            if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
        }
        return inside;
    }

    function segmentsCross(p1, p2, p3, p4) {
        function orient(a, b, c) { return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]); }
        return orient(p1, p2, p3) * orient(p1, p2, p4) < 0 && orient(p3, p4, p1) * orient(p3, p4, p2) < 0;
    }

    function overlapsBox(footprint, box) {
        if (footprint.polygon && footprint.polygon.length >= 3) {
            var poly = footprint.polygon;
            if (poly.some(function (p) { return insideBox(p, box); })) return true;
            var corners = [[box.west, box.south], [box.east, box.south], [box.east, box.north], [box.west, box.north]];
            if (corners.some(function (c) { return insidePolygon(c, poly); })) return true;
            for (var i = 0; i < poly.length; i++) {
                var a = poly[i], b = poly[(i + 1) % poly.length];
                for (var k = 0; k < 4; k++) if (segmentsCross(a, b, corners[k], corners[(k + 1) % 4])) return true;
            }
            return false;
        }
        if (!footprint.center) return false;
        // Without camera poses only the camera position is known: widen the view so
        // images taken just outside it, which may still look into it, are included.
        var padX = (box.east - box.west) * 0.5, padY = (box.north - box.south) * 0.5;
        return insideBox(footprint.center, { west: box.west - padX, east: box.east + padX, south: box.south - padY, north: box.north + padY });
    }

    var viewTimer = null;
    function renderViewImages() {
        clearTimeout(viewTimer);
        viewTimer = setTimeout(renderViewImagesNow, 150);
    }

    function renderViewImagesNow() {
        ui.viewPanel.hidden = !state.filterToView;
        if (!state.filterToView) { state.inView = []; drawFootprints(); renderMapMarkers(); return; }
        var box = mapBounds();
        var posed = state.footprintSource === 'cameras';
        var unposed = posed ? state.footprints.filter(function (fp) { return !fp.polygon; }).length : 0;
        state.inView = state.footprints.filter(function (fp) { return imageFor(fp.filename) && (!posed || fp.polygon) && overlapsBox(fp, box); });
        ui.viewCount.textContent = state.inView.length + ' of ' + (state.images.length - unposed) + ' images' + (unposed ? ' · ' + unposed + ' without a camera pose hidden' : '');
        ui.viewReason.textContent = state.footprintSource === 'cameras'
            ? 'Footprints come from this task’s camera positions and its range of ground heights, so they may include a little more than each image sees.'
            : 'This task has no camera poses yet, so images are matched by their GPS position. Images taken near the edge of the view may also cover it.';
        // Reuse existing thumbnails: rebuilding them on every map move restarts their
        // downloads, so slow thumbnails would flash and never finish loading.
        var existing = {};
        Array.prototype.forEach.call(ui.viewImages.querySelectorAll('.gcp-view-image'), function (node) { existing[node.dataset.filename] = node; });
        var nodes = state.inView.slice(0, 200).map(function (fp) {
            var button = existing[fp.filename];
            if (!button) {
                button = element('button', 'gcp-view-image');
                button.type = 'button';
                button.dataset.filename = fp.filename;
                button.title = 'Open ' + fp.filename;
                var img = element('img');
                img.loading = 'lazy';
                img.alt = '';
                img.src = thumbnailUrl(fp.filename, 320);
                button.appendChild(img);
                button.appendChild(element('span', '', fp.filename));
                button.addEventListener('click', function () { openViewer(fp.filename, state.inView.map(function (item) { return item.filename; }), true); });
                button.addEventListener('mouseenter', function () { state.hoverImage = fp.filename; drawFootprints(); });
                button.addEventListener('mouseleave', function () { state.hoverImage = null; drawFootprints(); });
            }
            button.classList.toggle('marked', !!observationFor(fp.filename));
            button.classList.toggle('proposed', !!proposalFor(fp.filename));
            return button;
        });
        if (state.inView.length > 200) nodes.push(element('p', 'gcp-help', t('Zoom the map in to narrow the list.')));
        if (!state.inView.length) nodes.push(element('p', 'gcp-help', 'No images cover this part of the map.'));
        ui.viewImages.replaceChildren.apply(ui.viewImages, nodes);
        drawFootprints();
        renderMapMarkers();
    }

    function drawFootprints() {
        ui.mapFootprints.replaceChildren();
        if (!state.filterToView) return;
        var width = ui.map.clientWidth, height = ui.map.clientHeight;
        var center = world(state.mapCenter.lon, state.mapCenter.lat, state.mapZoom);
        var shown = state.hoverImage ? state.inView.filter(function (fp) { return fp.filename === state.hoverImage; }).concat(state.inView) : state.inView;
        shown.slice(0, 60).reverse().forEach(function (fp) {
            if (!fp.polygon) return;
            var poly = document.createElementNS(SVG, 'polygon');
            poly.setAttribute('points', fp.polygon.map(function (p) {
                var at = world(p[0], p[1], state.mapZoom);
                return (at.x - center.x + width / 2).toFixed(1) + ',' + (at.y - center.y + height / 2).toFixed(1);
            }).join(' '));
            if (fp.filename === state.hoverImage) poly.setAttribute('class', 'hover');
            ui.mapFootprints.appendChild(poly);
        });
    }

    function thumbnailUrl(filename, size) {
        return '/api/projects/' + encodeURIComponent(state.task.project) + '/tasks/' + encodeURIComponent(taskId) + '/images/thumbnail/' + encodeURIComponent(filename) + '?size=' + size;
    }

    function zoomMapAt(event) {
        event.preventDefault();
        // Proportional to the scroll: about a quarter level per mouse-wheel notch, and
        // correspondingly less for the many small events a trackpad sends.
        var delta = event.deltaMode === 1 ? event.deltaY * 33 : event.deltaMode === 2 ? event.deltaY * 400 : event.deltaY;
        var next = Math.max(2, Math.min(22, state.mapZoom - delta * 0.0025));
        if (Math.abs(next - state.mapZoom) < 1e-4) return;
        var rect = ui.map.getBoundingClientRect();
        var dx = event.clientX - rect.left - rect.width / 2, dy = event.clientY - rect.top - rect.height / 2;
        var center = world(state.mapCenter.lon, state.mapCenter.lat, state.mapZoom);
        var under = lonLat(center.x + dx, center.y + dy, state.mapZoom);
        var at = world(under.lon, under.lat, next);
        state.mapZoom = next;
        state.mapCenter = lonLat(at.x - dx, at.y - dy, next);
        renderMap();
    }

    // ---- Zoomable image viewer ----------------------------------------------------

    function openViewer(filename, list, toMark) {
        var image = imageFor(filename);
        if (!image) return;
        var v = state.viewer;
        // Remember where focus was, only when the viewer opens (not when it steps to the
        // next photo), so closing it can put focus back there.
        if (!v.open) v.returnFocus = document.activeElement;
        v.open = true;
        v.filename = filename;
        v.allDone = false;
        v.list = list && list.length ? list.slice() : [filename];
        if (v.list.indexOf(filename) < 0) v.list.unshift(filename);
        ui.viewer.hidden = false;
        document.body.style.overflow = 'hidden';
        ui.viewerHires.hidden = true;
        ui.viewerHires.removeAttribute('src');
        ui.viewerBase.src = thumbnailUrl(filename, 1600);
        ui.viewerStage.style.width = image.width + 'px';
        ui.viewerStage.style.height = image.height + 'px';
        fitViewer();
        var target = observationFor(filename) || candidateFor(filename);
        if (toMark && target && finite(target.x) && finite(target.y)) centerViewer(target.x, target.y, Math.min(2, Math.max(1, v.fit * 6)));
        renderViewer();
        // Focus the dialog itself the first time; stepping keeps focus where it is.
        if (!ui.viewer.contains(document.activeElement)) ui.viewer.focus();
    }

    function closeViewer() {
        var v = state.viewer, back = v.returnFocus;
        v.open = false;
        v.returnFocus = null;
        ui.viewer.hidden = true;
        document.body.style.overflow = '';
        clearTimeout(v.hiresTimer);
        // The card that opened the viewer may have been redrawn by a mark or accept
        // while it was open; fall back to the card list.
        if (back && document.body.contains(back) && back.focus) back.focus();
        else ui.candidates.focus();
    }

    // Keep Tab inside the open viewer instead of walking the page behind it.
    function trapViewerFocus(event) {
        var items = Array.prototype.filter.call(ui.viewer.querySelectorAll('button, [href], input, select, [tabindex]:not([tabindex="-1"])'), function (node) {
            return !node.disabled && node.getClientRects().length > 0;
        });
        if (!items.length) { event.preventDefault(); ui.viewer.focus(); return; }
        var first = items[0], last = items[items.length - 1], active = document.activeElement;
        if (event.shiftKey && (active === first || active === ui.viewer || !ui.viewer.contains(active))) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && (active === last || !ui.viewer.contains(active))) { event.preventDefault(); first.focus(); }
    }

    function fitViewer() {
        var v = state.viewer, image = imageFor(v.filename);
        var vw = ui.viewerViewport.clientWidth, vh = ui.viewerViewport.clientHeight;
        v.fit = Math.min(vw / image.width, vh / image.height);
        v.scale = v.fit;
        v.tx = (vw - image.width * v.scale) / 2;
        v.ty = (vh - image.height * v.scale) / 2;
    }

    function centerViewer(x, y, scale) {
        var v = state.viewer;
        v.scale = scale;
        v.tx = ui.viewerViewport.clientWidth / 2 - x * scale;
        v.ty = ui.viewerViewport.clientHeight / 2 - y * scale;
    }

    function zoomViewer(factor, clientX, clientY) {
        var v = state.viewer;
        var rect = ui.viewerViewport.getBoundingClientRect();
        var cx = clientX === undefined ? rect.width / 2 : clientX - rect.left;
        var cy = clientY === undefined ? rect.height / 2 : clientY - rect.top;
        var next = Math.max(v.fit * 0.5, Math.min(8, v.scale * factor));
        var sx = (cx - v.tx) / v.scale, sy = (cy - v.ty) / v.scale;
        v.scale = next;
        v.tx = cx - sx * next;
        v.ty = cy - sy * next;
        renderViewer();
    }

    function viewerMark(x, y, cls, title) {
        var v = state.viewer;
        var node = element('div', 'gcp-viewer-mark ' + cls);
        node.appendChild(element('span'));
        node.style.left = (v.tx + x * v.scale) + 'px';
        node.style.top = (v.ty + y * v.scale) + 'px';
        node.title = title;
        ui.viewerMarks.appendChild(node);
    }

    function renderViewer() {
        var v = state.viewer;
        if (!v.open) return;
        var image = imageFor(v.filename);
        if (!image) { closeViewer(); return; }
        ui.viewerStage.style.transform = 'translate(' + v.tx + 'px,' + v.ty + 'px) scale(' + v.scale + ')';
        ui.viewerTitle.textContent = v.filename;
        var left = v.list.filter(function (filename) { return !isDecided(filename); }).length;
        ui.viewerIndex.textContent = (v.list.indexOf(v.filename) + 1) + ' / ' + v.list.length + (left ? ' · ' + left + ' to decide' : ' · all decided');
        ui.viewerZoom.textContent = Math.round(v.scale * 100) + '%';
        var point = currentPoint();
        var observation = observationFor(v.filename);
        var candidate = candidateFor(v.filename);
        var proposal = proposalFor(v.filename);
        ui.viewerStatus.className = 'gcp-viewer-status' + (observation ? ' confirmed' : '');
        ui.viewerStatus.textContent = !point ? 'Select or add a point to place marks'
            : observation ? point.id + (observation.source === 'accepted' ? ': accepted proposal at ' : ': your mark at ') + observation.x + ', ' + observation.y + '. Drag to adjust'
            : proposal && candidate.segment ? point.id + ': proposed mark on the line the point must lie on. Drag it to the exact spot, accept (A), or remove (Delete)'
            : proposal ? point.id + ': proposed mark. Drag it to the exact spot, accept (A), or remove (Delete)'
            : candidate && candidate.segment ? point.id + ': click on the line where the point is'
            : point.id + ': click the point in this image';
        if (v.allDone && point && isDecided(v.filename)) ui.viewerStatus.textContent += '. Every image in this list is decided';
        ui.viewerRemove.style.display = observation ? '' : 'none';
        ui.viewerAccept.style.display = proposal ? '' : 'none';
        ui.viewerReject.style.display = proposal ? '' : 'none';
        // Past about 3x, show source pixels as crisp squares so a mark can be placed on one.
        ui.viewerStage.classList.toggle('gcp-pixelated', v.scale >= 3);
        ui.viewerMarks.replaceChildren();
        if (candidate && candidate.segment && !observation) {
            var svg = document.createElementNS(SVG, 'svg');
            svg.setAttribute('class', 'gcp-viewer-segment');
            var clip = document.createElementNS(SVG, 'clipPath');
            clip.setAttribute('id', 'gcp-viewer-clip');
            var rect = document.createElementNS(SVG, 'rect');
            rect.setAttribute('x', v.tx); rect.setAttribute('y', v.ty);
            rect.setAttribute('width', image.width * v.scale); rect.setAttribute('height', image.height * v.scale);
            clip.appendChild(rect);
            svg.appendChild(clip);
            var line = document.createElementNS(SVG, 'polyline');
            line.setAttribute('clip-path', 'url(#gcp-viewer-clip)');
            line.setAttribute('points', candidate.segment.map(function (p) { return (v.tx + p[0] * v.scale).toFixed(1) + ',' + (v.ty + p[1] * v.scale).toFixed(1); }).join(' '));
            svg.appendChild(line);
            ui.viewerMarks.appendChild(svg);
        }
        if (v.dragMark) viewerMark(v.dragMark.x, v.dragMark.y, 'confirmed', 'Moving mark');
        else {
            if (candidate && finite(candidate.x) && finite(candidate.y) && !observation) viewerMark(candidate.x, candidate.y, proposal ? 'suggested' : 'suggested faint', proposal ? 'Proposed mark: drag to move' : 'Predicted position');
            if (observation) viewerMark(observation.x, observation.y, observation.source === 'accepted' ? 'confirmed accepted' : 'confirmed', (observation.source === 'accepted' ? 'Accepted proposal' : 'Your mark') + ': drag to move');
        }
        scheduleHires();
    }

    function scheduleHires() {
        var v = state.viewer;
        clearTimeout(v.hiresTimer);
        v.hiresTimer = setTimeout(loadHires, 160);
    }

    function loadHires() {
        var v = state.viewer, image = imageFor(v.filename);
        if (!v.open || !image) return;
        var base = ui.viewerBase.naturalWidth ? ui.viewerBase.naturalWidth / image.width : 1600 / Math.max(image.width, image.height);
        var density = window.devicePixelRatio || 1;
        if (v.scale * density <= base * 1.1) { ui.viewerHires.hidden = true; v.hiresToken += 1; return; }
        var vw = ui.viewerViewport.clientWidth, vh = ui.viewerViewport.clientHeight;
        var left = Math.max(0, -v.tx / v.scale), top = Math.max(0, -v.ty / v.scale);
        var right = Math.min(image.width, (vw - v.tx) / v.scale), bottom = Math.min(image.height, (vh - v.ty) / v.scale);
        if (right <= left || bottom <= top) return;
        var padX = (right - left) * 0.15, padY = (bottom - top) * 0.15;
        left = Math.max(0, left - padX); top = Math.max(0, top - padY);
        right = Math.min(image.width, right + padX); bottom = Math.min(image.height, bottom + padY);
        var rw = Math.ceil(right - left), rh = Math.ceil(bottom - top);
        var size = Math.max(32, Math.min(2048, Math.ceil(Math.max(rw, rh) * Math.min(1, v.scale * density))));
        var token = ++v.hiresToken, filename = v.filename;
        var url = apiBase + 'crop/' + encodeURIComponent(filename) + '?x=' + ((left + right) / 2).toFixed(1) + '&y=' + ((top + bottom) / 2).toFixed(1) + '&rw=' + rw + '&rh=' + rh + '&size=' + size;
        fetch(url, { credentials: 'same-origin' }).then(function (response) {
            if (!response.ok) throw new Error('crop');
            return response.blob().then(function (blob) {
                return { blob: blob, left: Number(response.headers.get('X-GCP-Left')), top: Number(response.headers.get('X-GCP-Top')), width: Number(response.headers.get('X-GCP-Width')), height: Number(response.headers.get('X-GCP-Height')) };
            });
        }).then(function (crop) {
            if (token !== v.hiresToken || filename !== v.filename || !v.open) return;
            var objectUrl = URL.createObjectURL(crop.blob);
            // Decode into a fresh element and swap it in only once it is ready, so the
            // previous detail (or the thumbnail) stays visible meanwhile.
            var img = element('img');
            img.alt = '';
            img.draggable = false;
            img.style.left = crop.left + 'px';
            img.style.top = crop.top + 'px';
            img.style.width = crop.width + 'px';
            img.style.height = crop.height + 'px';
            img.onload = function () {
                URL.revokeObjectURL(objectUrl);
                if (token !== v.hiresToken || filename !== v.filename || !v.open) return;
                img.id = 'gcp-viewer-hires';
                ui.viewerHires.replaceWith(img);
                ui.viewerHires = img;
            };
            img.onerror = function () { URL.revokeObjectURL(objectUrl); };
            img.src = objectUrl;
        }).catch(function () { /* the thumbnail stays visible */ });
    }

    function stepViewer(delta) {
        // Browse in list order; stop at the ends instead of wrapping around.
        var v = state.viewer;
        var next = v.list[v.list.indexOf(v.filename) + delta];
        if (next) openViewer(next, v.list, true);
    }

    function nextUndecided() {
        // The next image in the list with no mark and no removed proposal; earlier
        // images that are still undecided come after the end of the list.
        var v = state.viewer, index = v.list.indexOf(v.filename);
        var order = v.list.slice(index + 1).concat(v.list.slice(0, Math.max(0, index)));
        var next = order.find(function (filename) { return !isDecided(filename); });
        if (next) { openViewer(next, v.list, true); return; }
        v.allDone = true;
        renderViewer();
    }

    function viewerTarget() {
        // The mark a drag can move: the user's mark, or the proposal if there is none.
        var filename = state.viewer.filename;
        return observationFor(filename) || proposalFor(filename);
    }

    function nearTarget(event) {
        var v = state.viewer, target = viewerTarget();
        if (!target || !finite(target.x) || !finite(target.y)) return null;
        var rect = ui.viewerViewport.getBoundingClientRect();
        var sx = rect.left + v.tx + target.x * v.scale, sy = rect.top + v.ty + target.y * v.scale;
        return Math.hypot(event.clientX - sx, event.clientY - sy) <= 18 ? target : null;
    }

    function viewerSource(event) {
        var v = state.viewer, rect = ui.viewerViewport.getBoundingClientRect();
        return { x: (event.clientX - rect.left - v.tx) / v.scale, y: (event.clientY - rect.top - v.ty) / v.scale };
    }

    function viewerPointerDown(event) {
        if (event.button !== 0) return;
        var v = state.viewer, target = currentPoint() ? nearTarget(event) : null;
        v.drag = { x: event.clientX, y: event.clientY, tx: v.tx, ty: v.ty, moved: false, mark: !!target };
        if (target) {
            // Keep the grab offset so the mark does not jump to the cursor.
            var at = viewerSource(event);
            v.drag.offsetX = target.x - at.x;
            v.drag.offsetY = target.y - at.y;
        }
        ui.viewerViewport.setPointerCapture(event.pointerId);
    }

    function viewerPointerMove(event) {
        var v = state.viewer;
        if (!v.drag) {
            ui.viewerViewport.classList.toggle('over-mark', !!(currentPoint() && nearTarget(event)));
            return;
        }
        var dx = event.clientX - v.drag.x, dy = event.clientY - v.drag.y;
        if (!v.drag.moved && Math.abs(dx) + Math.abs(dy) > 3) {
            v.drag.moved = true;
            ui.viewerViewport.classList.add(v.drag.mark ? 'moving-mark' : 'dragging');
        }
        if (!v.drag.moved) return;
        if (v.drag.mark) {
            var at = viewerSource(event);
            v.dragMark = { x: at.x + v.drag.offsetX, y: at.y + v.drag.offsetY };
        } else {
            v.tx = v.drag.tx + dx;
            v.ty = v.drag.ty + dy;
        }
        renderViewer();
    }

    function viewerPointerUp(event) {
        var v = state.viewer;
        if (!v.drag) return;
        var drag = v.drag, moved = drag.moved, dropped = v.dragMark;
        v.drag = null;
        v.dragMark = null;
        ui.viewerViewport.classList.remove('dragging', 'moving-mark');
        if (drag.mark && moved && dropped) { observe(v.filename, dropped.x, dropped.y); return; }
        if (moved) { renderViewer(); return; }
        if (drag.mark) return;  // a click on the mark itself leaves it where it is
        if (!currentPoint()) { showNotice('Select or add a point before placing marks.', 'warning'); return; }
        var at = viewerSource(event);
        observe(v.filename, at.x, at.y);
    }

    function loadState() {
        api('state').then(function (result) {
            state.task = { project: result.project, name: result.task_name, id: result.task_id || taskId };
            state.images = result.images || [];
            state.draft = result.draft || { crs: 'EPSG:4326', vertical_datum: 'unknown', z_units: 'unknown', points: [] };
            state.draft.points = state.draft.points || [];
            state.draft.crs = state.draft.crs || 'EPSG:4326';
            state.draft.vertical_datum = state.draft.vertical_datum || 'unknown';
            state.draft.z_units = state.draft.z_units || 'unknown';
            state.revision = result.revision === undefined ? null : result.revision;
            state.hasDsm = !!result.has_dsm;
            state.hasTerrain = !!result.has_terrain;
            state.hasOrthophoto = !!result.has_orthophoto;
            state.canFillHeights = state.hasDsm || state.hasTerrain;
            ui.heightRow.hidden = !state.canFillHeights;
            ui.fillHeights.hidden = ui.heightRow.hidden;
            ui.orthoRow.hidden = !state.hasOrthophoto;
            if (!state.hasOrthophoto) { ui.orthoToggle.checked = false; state.showOrthophoto = false; }
            ui.crs.value = state.draft.crs;
            ui.csvCrs.value = state.draft.crs;
            ui.verticalDatum.value = state.draft.vertical_datum;
            ui.zUnits.value = state.draft.z_units;
            ui.subtitle.textContent = (result.task_name || 'Task') + ' · ' + state.images.length + ' images';
            ui.mode.textContent = result.mode === 'refine' ? 'Refine mode' : 'Fresh mode';
            ui.mode.title = result.mode === 'refine'
                ? 'This task has finished processing, so its camera positions are used to predict where each point appears in the photos.'
                : 'This task has not been processed yet, so photos are suggested from their GPS position only. Expect to mark more photos by hand.';
            var first = state.images.map(gpsOf).find(function (gps) { return !!gps; });
            if (first) state.mapCenter = first;
            renderLinks(result);
            if (result.applied_task_submittable && result.applied_task_id) {
                // A copy made earlier is still waiting to be submitted
                state.appliedTaskId = result.applied_task_id;
                ui.applyResult.textContent = result.applied_task_id === taskId ? 'The GCP file is on this task. Processing has not started.' : 'A copy with this GCP file is ready and has not been processed yet.';
                ui.submitPanel.hidden = false;
            }
            resetForm(); renderMap(); loadFootprints();
            if (state.draft.points.length) selectPoint(0);
            if (!state.images.length) showNotice('No task images are available yet.', 'warning');
        }).catch(fail);
    }

    var howto = $('gcp-howto');
    // Open on the first visit only: it is stored as closed from then on, and the user's own
    // choice (the toggle below) replaces that.
    try {
        var seen = window.localStorage.getItem('guidedgcp.howto');
        if (seen === 'closed') howto.open = false;
        else if (seen === null) window.localStorage.setItem('guidedgcp.howto', 'closed');
    } catch (e) { /* storage blocked */ }
    howto.addEventListener('toggle', function () {
        try { window.localStorage.setItem('guidedgcp.howto', howto.open ? 'open' : 'closed'); } catch (e) { /* storage blocked */ }
    });

    ui.csvToggle.addEventListener('click', function () {
        var show = ui.csvPanel.hidden;
        ui.csvPanel.hidden = !show;
        ui.csvToggle.setAttribute('aria-expanded', show ? 'true' : 'false');
        if (show) { ui.csvPanel.scrollIntoView({ block: 'nearest' }); ui.csvCrs.focus(); }
    });
    ui.addPoint.addEventListener('click', addOrUpdatePoint);
    $('gcp-new-point').addEventListener('click', resetForm);
    $('gcp-preview').addEventListener('click', previewSurvey);
    ui.sampleHeight.addEventListener('click', sampleHeight);
    ui.fillHeights.addEventListener('click', fillMissingHeights);
    ui.imageQuery.addEventListener('input', manualMatches);
    $('gcp-add-image').addEventListener('click', manualMatches);
    $('gcp-save').addEventListener('click', saveDraft);
    $('gcp-export').addEventListener('click', exportFile);
    $('gcp-apply').addEventListener('click', function () { applyDraft(false); });
    ui.fillHeightsStep.addEventListener('click', fillMissingHeights);
    $('gcp-submit').addEventListener('click', submitTask);
    ui.basemap.addEventListener('change', renderMap);
    ui.orthoToggle.addEventListener('change', function () {
        state.showOrthophoto = state.hasOrthophoto && ui.orthoToggle.checked;
        renderMap();
        if (state.showOrthophoto) showNotice('Task orthophoto shown for comparison. Hide it before choosing an external map coordinate.', 'warning');
    });
    $('gcp-zoom-in').addEventListener('click', function () { state.mapZoom = Math.min(22, Math.round(state.mapZoom) + 1); renderMap(); });
    $('gcp-zoom-out').addEventListener('click', function () { state.mapZoom = Math.max(2, Math.round(state.mapZoom) - 1); renderMap(); });
    ui.map.addEventListener('wheel', zoomMapAt, { passive: false });
    ui.viewFilter.addEventListener('change', function () { state.filterToView = ui.viewFilter.checked; renderViewImages(); });
    ui.viewerViewport.addEventListener('wheel', function (event) { event.preventDefault(); zoomViewer(Math.exp(-event.deltaY * 0.0018), event.clientX, event.clientY); }, { passive: false });
    ui.viewerViewport.addEventListener('pointerdown', viewerPointerDown);
    ui.viewerViewport.addEventListener('pointermove', viewerPointerMove);
    ui.viewerViewport.addEventListener('pointerup', viewerPointerUp);
    ui.viewerViewport.addEventListener('pointercancel', function () { state.viewer.drag = null; ui.viewerViewport.classList.remove('dragging'); });
    ui.viewerBase.addEventListener('load', scheduleHires);
    $('gcp-viewer-close').addEventListener('click', closeViewer);
    $('gcp-viewer-in').addEventListener('click', function () { zoomViewer(1.6); });
    $('gcp-viewer-out').addEventListener('click', function () { zoomViewer(1 / 1.6); });
    $('gcp-viewer-fit').addEventListener('click', function () { fitViewer(); renderViewer(); });
    $('gcp-viewer-native').addEventListener('click', function () { zoomViewer(1 / state.viewer.scale); });
    $('gcp-viewer-prev').addEventListener('click', function () { stepViewer(-1); });
    $('gcp-viewer-next').addEventListener('click', function () { stepViewer(1); });
    $('gcp-viewer-todo').addEventListener('click', nextUndecided);
    $('gcp-viewer-goto').addEventListener('click', function () {
        var target = observationFor(state.viewer.filename) || candidateFor(state.viewer.filename);
        if (target && finite(target.x) && finite(target.y)) { centerViewer(target.x, target.y, Math.max(state.viewer.scale, 1)); renderViewer(); }
        else showNotice('No mark or prediction in this image yet.', 'warning');
    });
    ui.viewerRemove.addEventListener('click', function () { removeMark(state.viewer.filename); });
    ui.viewerAccept.addEventListener('click', function () { acceptProposal(state.viewer.filename); nextUndecided(); });
    ui.viewerReject.addEventListener('click', function () { removeProposal(state.viewer.filename); nextUndecided(); });
    document.addEventListener('keydown', function (event) {
        if (!state.viewer.open) return;
        if (event.key === 'Tab') { trapViewerFocus(event); return; }
        if (event.key === 'Escape') closeViewer();
        else if (event.key === 'ArrowRight') stepViewer(1);
        else if (event.key === 'ArrowLeft') stepViewer(-1);
        else if (event.key === '+' || event.key === '=') zoomViewer(1.6);
        else if (event.key === '-') zoomViewer(1 / 1.6);
        else if (event.key === '0') { fitViewer(); renderViewer(); }
        else if (event.key === '1') zoomViewer(1 / state.viewer.scale);
        else if (event.key === 'n' || event.key === 'N') nextUndecided();
        else if ((event.key === 'a' || event.key === 'A') && proposalFor(state.viewer.filename)) { acceptProposal(state.viewer.filename); nextUndecided(); }
        else if ((event.key === 'Delete' || event.key === 'Backspace') && proposalFor(state.viewer.filename)) { removeProposal(state.viewer.filename); nextUndecided(); }
        else return;
        event.preventDefault();
    });
    ui.map.addEventListener('pointerdown', startMapDrag);
    ui.map.addEventListener('pointermove', moveMapDrag);
    ui.map.addEventListener('pointerup', endMapDrag);
    ui.map.addEventListener('pointercancel', function () { state.drag = null; });
    ui.crs.addEventListener('change', function () {
        if (state.draft.points.length) { ui.crs.value = state.draft.crs; showNotice('Export CRS cannot be changed while points exist. Remove points or create a new draft.', 'warning'); }
        else { state.draft.crs = ui.crs.value.trim(); setDirty(); }
    });
    ui.verticalDatum.addEventListener('change', setDirty);
    ui.zUnits.addEventListener('change', setDirty);
    window.addEventListener('resize', function () { renderMap(); if (state.viewer.open) renderViewer(); });
    window.addEventListener('beforeunload', function (event) {
        if (!state.dirty) return;
        event.preventDefault();
        event.returnValue = '';
    });
    loadState();
}());
