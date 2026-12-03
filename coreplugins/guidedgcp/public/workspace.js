(function () {
    'use strict';

    var root = document.getElementById('guided-gcp');
    if (!root) return;

    var taskId = root.getAttribute('data-task-id');
    var apiBase = '/api/plugins/guidedgcp/task/' + encodeURIComponent(taskId) + '/';
    var $ = function (id) { return document.getElementById(id); };
    var ui = {
        notice: $('gcp-notice'), subtitle: $('gcp-subtitle'), mode: $('gcp-mode'),
        crs: $('gcp-crs'), csvCrs: $('gcp-csv-crs'), verticalDatum: $('gcp-vertical-datum'), zUnits: $('gcp-z-units'),
        id: $('gcp-point-id'), x: $('gcp-x'), y: $('gcp-y'),
        z: $('gcp-z'), role: $('gcp-role'), source: $('gcp-source'),
        heightRow: $('gcp-height-row'), sampleHeight: $('gcp-sample-height'), heightHint: $('gcp-height-hint'),
        sourceDetail: $('gcp-source-detail'), addPoint: $('gcp-add-point'),
        points: $('gcp-point-list'), pointCount: $('gcp-point-count'),
        observationCount: $('gcp-observation-count'), candidates: $('gcp-candidates'),
        candidateReason: $('gcp-candidate-reason'), imageQuery: $('gcp-image-query'),
        csv: $('gcp-csv'), preview: $('gcp-survey-preview'), map: $('gcp-map'),
        mapTiles: $('gcp-map-tiles'), mapOrthophoto: $('gcp-map-orthophoto'), mapMarkers: $('gcp-map-markers'),
        mapStatus: $('gcp-map-status'), mapAttribution: $('gcp-map-attribution'), basemap: $('gcp-basemap'),
        orthoRow: $('gcp-ortho-row'), orthoToggle: $('gcp-ortho-toggle'),
        approxRow: $('gcp-approx-confirm-row'), approxConfirm: $('gcp-approx-confirm'),
        submitPanel: $('gcp-submit-panel'), applyResult: $('gcp-apply-result'),
        computeConfirm: $('gcp-compute-confirm')
    };
    var state = {
        task: null, images: [], draft: { crs: 'EPSG:4326', vertical_datum: 'unknown', z_units: 'unknown', points: [] }, revision: null,
        selected: -1, candidates: [], manualMatches: [], dirty: false,
        surveyRows: [], surveyErrors: [], surveyFilename: '', surveyPage: 0,
        appliedTaskId: null, mapReady: false, hasDsm: false, hasOrthophoto: false, showOrthophoto: false,
        mapCenter: { lon: -97.74, lat: 30.28 }, mapZoom: 17,
        drag: null
    };
    var basemaps = {
        esri: {
            name: 'Esri Satellite',
            tile: function (z, x, y) { return 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/' + z + '/' + y + '/' + x; }
        },
        osm: {
            name: 'OpenStreetMap',
            tile: function (z, x, y) { return 'https://tile.openstreetmap.org/' + z + '/' + x + '/' + y + '.png'; }
        }
    };

    function cookie(name) {
        var found = document.cookie.split('; ').filter(function (part) { return part.indexOf(name + '=') === 0; })[0];
        return found ? decodeURIComponent(found.substring(name.length + 1)) : '';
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
                var message = body;
                try {
                    var parsed = JSON.parse(body);
                    message = parsed.detail || parsed.error || parsed.message || JSON.stringify(parsed);
                } catch (ignore) { /* keep server text */ }
                throw new Error(message || response.statusText || ('HTTP ' + response.status));
            });
            return response.json();
        });
    }

    function showNotice(message, kind) {
        ui.notice.textContent = message;
        ui.notice.className = 'gcp-notice' + (kind ? ' ' + kind : '');
        ui.notice.hidden = false;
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
        ui.heightHint.textContent = 'Select a control point to sample this task’s DSM. The value is only a suggestion.';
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
        ui.heightHint.textContent = point.role === 'checkpoint'
            ? 'Checkpoints need independently measured heights; task DSM sampling is unavailable.'
            : 'A DSM height inherits this task’s errors. Confirm its datum and units, then click Update point.';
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
                role: role, observations: existing ? existing.observations || [] : []
            };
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
            var row = element('div', 'gcp-point' + (index === state.selected ? ' selected' : ''));
            var select = element('button', 'gcp-point-select', point.id);
            select.type = 'button';
            select.title = 'Select ' + point.id;
            select.addEventListener('click', function () { selectPoint(index); });
            var info = element('small', '', (point.role === 'checkpoint' ? 'Checkpoint' : point.source !== 'survey' ? 'Approximate' : 'Control') + ' · ' + ((point.observations || []).length) + ' images');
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
        ui.observationCount.textContent = selected ? (selected.observations || []).length + ' confirmed' : 'Choose a point';
    }

    function manualMatches() {
        var query = ui.imageQuery.value.trim().toLowerCase();
        state.manualMatches = query ? state.images.filter(function (image) { return image.filename.toLowerCase().indexOf(query) >= 0; }).slice(0, 20).map(function (image) { return { filename: image.filename, mode: 'manual' }; }) : [];
        renderCandidates();
    }

    function requestCandidates() {
        var point = currentPoint();
        state.candidates = [];
        renderCandidates();
        if (!point) return;
        ui.candidateReason.textContent = 'Finding likely images…';
        var requestPoint = Object.assign({}, point, { crs: state.draft.crs });
        api('candidates', { method: 'POST', body: JSON.stringify({ point: requestPoint, crs: state.draft.crs }) }).then(function (result) {
            if (point !== currentPoint()) return;
            state.candidates = result.candidates || [];
            ui.candidateReason.textContent = result.reason || (state.candidates.length ? 'Suggestions need your confirmation.' : 'No projected images found. Search for an image by filename.');
            renderCandidates();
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
        var mark = { filename: filename, x: Number(x.toFixed(2)), y: Number(y.toFixed(2)) };
        if (previous) { previous.x = mark.x; previous.y = mark.y; }
        else observations.push(mark);
        setDirty();
        renderPoints();
        renderCandidates();
        showNotice('Marked ' + filename + '. Confirm the same point in other overlapping images.');
    }

    function imageClickPosition(event, image, left, top, scale) {
        var rect = event.currentTarget.getBoundingClientRect();
        var px = (event.clientX - rect.left) / rect.width;
        var py = (event.clientY - rect.top) / rect.height;
        return { x: left + px * scale.width, y: top + py * scale.height };
    }

    function crosshair(wrapper, xPercent, yPercent) {
        var marker = element('span', 'gcp-crosshair');
        marker.style.left = (100 * xPercent) + '%';
        marker.style.top = (100 * yPercent) + '%';
        wrapper.appendChild(marker);
    }

    function cropPreview(wrapper, candidate, image, observation) {
        var x = observation ? observation.x : candidate.x;
        var y = observation ? observation.y : candidate.y;
        if (!finite(x) || !finite(y)) return;
        var url = apiBase + 'crop/' + encodeURIComponent(image.filename) + '?x=' + encodeURIComponent(x) + '&y=' + encodeURIComponent(y) + '&size=500';
        fetch(url, { credentials: 'same-origin' }).then(function (response) {
            if (!response.ok) throw new Error('Could not load crop');
            return response.blob().then(function (blob) {
                return { blob: blob, left: Number(response.headers.get('X-GCP-Left')), top: Number(response.headers.get('X-GCP-Top')), width: Number(response.headers.get('X-GCP-Width')), height: Number(response.headers.get('X-GCP-Height')) };
            });
        }).then(function (crop) {
            if (!document.body.contains(wrapper) || !finite(crop.left) || !finite(crop.top) || !finite(crop.width) || !finite(crop.height) || crop.width <= 0 || crop.height <= 0) return;
            var imageUrl = URL.createObjectURL(crop.blob);
            var picture = element('img');
            picture.src = imageUrl;
            picture.alt = 'Crop from ' + image.filename + '. Click to confirm or correct the mark.';
            picture.addEventListener('load', function () { URL.revokeObjectURL(imageUrl); });
            var stage = element('div', 'gcp-image-stage');
            stage.appendChild(picture);
            wrapper.replaceChildren(stage);
            var pointX = (x - crop.left) / crop.width;
            var pointY = (y - crop.top) / crop.height;
            if (pointX >= 0 && pointX <= 1 && pointY >= 0 && pointY <= 1) crosshair(stage, pointX, pointY);
            picture.addEventListener('click', function (event) {
                var rect = picture.getBoundingClientRect();
                observe(image.filename, crop.left + (event.clientX - rect.left) / rect.width * crop.width, crop.top + (event.clientY - rect.top) / rect.height * crop.height);
            });
        }).catch(function () { wrapper.textContent = 'Crop unavailable. Use the full image.'; });
    }

    function renderCandidates() {
        ui.candidates.replaceChildren();
        var point = currentPoint();
        if (!point) { ui.candidateReason.textContent = 'Select a point to find likely overlapping images.'; return; }
        var selected = {};
        var entries = [];
        state.candidates.concat(state.manualMatches).forEach(function (candidate) {
            if (candidate && candidate.filename && !selected[candidate.filename] && imageFor(candidate.filename)) {
                selected[candidate.filename] = true;
                entries.push(candidate);
            }
        });
        (point.observations || []).forEach(function (mark) {
            if (!selected[mark.filename] && imageFor(mark.filename)) { selected[mark.filename] = true; entries.push({ filename: mark.filename, mode: 'confirmed' }); }
        });
        entries.slice(0, 30).forEach(function (candidate) {
            var image = imageFor(candidate.filename);
            var observation = (point.observations || []).find(function (item) { return item.filename === image.filename; });
            var card = element('article', 'gcp-candidate');
            var head = element('div', 'gcp-candidate-head');
            head.appendChild(element('strong', '', image.filename));
            head.appendChild(element('span', observation ? 'Confirmed' : finite(candidate.x) && finite(candidate.y) ? 'Suggested' : 'Manual'));
            card.appendChild(head);
            if (observation) card.appendChild(element('p', 'gcp-observed', 'Mark: ' + observation.x + ', ' + observation.y));
            if (finite(candidate.x) && finite(candidate.y)) {
                var crop = element('div', 'gcp-image-wrap', 'Loading crop…');
                card.appendChild(crop);
                cropPreview(crop, candidate, image, observation);
            }
            var full = element('div', 'gcp-image-wrap');
            var fullStage = element('div', 'gcp-image-stage');
            var picture = element('img');
            picture.loading = 'lazy';
            picture.src = '/api/projects/' + encodeURIComponent(state.task.project) + '/tasks/' + encodeURIComponent(taskId) + '/images/thumbnail/' + encodeURIComponent(image.filename) + '?size=1000';
            picture.alt = 'Full image ' + image.filename + '. Click to mark the point.';
            fullStage.appendChild(picture);
            full.appendChild(fullStage);
            var mark = observation || candidate;
            if (finite(mark.x) && finite(mark.y) && image.width && image.height) crosshair(fullStage, mark.x / image.width, mark.y / image.height);
            picture.addEventListener('click', function (event) {
                var pos = imageClickPosition(event, image, 0, 0, { width: image.width, height: image.height });
                observe(image.filename, pos.x, pos.y);
            });
            card.appendChild(full);
            var actions = element('div', 'gcp-candidate-actions');
            var fullLabel = element('span', 'gcp-help', 'Click the crop or full image to mark.');
            actions.appendChild(fullLabel);
            if (observation) {
                var skip = element('button', 'btn btn-default btn-xs', 'Remove mark');
                skip.type = 'button';
                skip.addEventListener('click', function () {
                    point.observations = point.observations.filter(function (item) { return item.filename !== image.filename; });
                    setDirty(); renderPoints(); renderCandidates();
                });
                actions.appendChild(skip);
            }
            card.appendChild(actions);
            ui.candidates.appendChild(card);
        });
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
        function marker(position, cls, title) {
            var at = world(position.lon, position.lat, state.mapZoom);
            var px = at.x - center.x + width / 2, py = at.y - center.y + height / 2;
            if (px < 0 || py < 0 || px >= width || py >= height) return;
            var node = element('div', 'gcp-map-marker ' + cls);
            node.style.left = px + 'px'; node.style.top = py + 'px'; node.title = title;
            ui.mapMarkers.appendChild(node);
        }
        state.images.forEach(function (image) { var gps = gpsOf(image); if (gps) marker(gps, 'image', image.filename); });
        if (state.draft.crs.toUpperCase() === 'EPSG:4326') state.draft.points.forEach(function (point, index) {
            marker({ lon: Number(point.x), lat: Number(point.y) }, 'point' + (index === state.selected ? ' active' : ''), point.id);
        });
    }

    function renderMap() {
        ui.mapTiles.replaceChildren();
        ui.mapOrthophoto.replaceChildren();
        ui.mapOrthophoto.hidden = !state.showOrthophoto;
        state.mapReady = false;
        ui.mapStatus.textContent = 'Loading external tiles…';
        var width = ui.map.clientWidth, height = ui.map.clientHeight;
        var z = state.mapZoom, max = Math.pow(2, z), center = world(state.mapCenter.lon, state.mapCenter.lat, z);
        var left = center.x - width / 2, top = center.y - height / 2;
        var firstX = Math.floor(left / 256), firstY = Math.floor(top / 256);
        var lastX = Math.floor((left + width) / 256), lastY = Math.floor((top + height) / 256);
        var provider = basemaps[ui.basemap.value];
        ui.mapAttribution.innerHTML = ui.basemap.value === 'esri'
            ? 'Imagery &copy; Esri and its data providers. Map positions are approximate.'
            : 'Map data &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap contributors</a>. Map positions are approximate.';
        for (var ty = firstY; ty <= lastY; ty += 1) {
            if (ty < 0 || ty >= max) continue;
            for (var tx = firstX; tx <= lastX; tx += 1) {
                var wrapped = ((tx % max) + max) % max;
                var tile = element('img');
                tile.alt = '';
                tile.draggable = false;
                tile.style.left = (tx * 256 - left) + 'px';
                tile.style.top = (ty * 256 - top) + 'px';
                tile.addEventListener('load', function () {
                    if (!ui.mapTiles.contains(this)) return;
                    state.mapReady = true;
                    ui.mapStatus.textContent = provider.name + ' · click to add an approximate point';
                });
                tile.src = provider.tile(z, wrapped, ty);
                ui.mapTiles.appendChild(tile);
                if (state.showOrthophoto && state.task) {
                    var overlay = element('img');
                    overlay.alt = '';
                    overlay.draggable = false;
                    overlay.style.left = (tx * 256 - left) + 'px';
                    overlay.style.top = (ty * 256 - top) + 'px';
                    overlay.addEventListener('error', function () { this.remove(); });
                    overlay.src = '/api/projects/' + encodeURIComponent(state.task.project) + '/tasks/' + encodeURIComponent(taskId) + '/orthophoto/tiles/' + z + '/' + wrapped + '/' + ty + '.png';
                    ui.mapOrthophoto.appendChild(overlay);
                }
            }
        }
        renderMapMarkers();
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

    function sampleHeight() {
        var point = currentPoint();
        if (!state.hasDsm || !point) { showNotice('Select a point on a task with a DSM first.', 'warning'); return; }
        if (point.role === 'checkpoint') { showNotice('A checkpoint height must be measured independently of this task.', 'warning'); return; }
        api('height', { method: 'POST', body: JSON.stringify({ point: { x: point.x, y: point.y, crs: state.draft.crs } }) }).then(function (result) {
            if (point !== currentPoint()) return;
            ui.z.value = result.z;
            ui.heightHint.textContent = 'Suggested ' + result.z + ' from Task DSM. This repeats first-run height error. Confirm the vertical datum and units, then click Update point to use it.';
            showNotice('Task DSM height filled into the form only. Confirm its datum and units before updating the point; it is not saved yet.', 'warning');
        }).catch(fail);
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
            if (!response.ok) return response.text().then(function (body) { throw new Error(body); });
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

    function applyDraft() {
        if (!requireSaved()) return;
        var approximate = state.draft.points.some(function (point) { return point.source !== 'survey'; });
        if (approximate && !ui.approxConfirm.checked) { showNotice('Confirm the approximate-coordinate warning before applying.', 'warning'); return; }
        if (!window.confirm('Apply this GCP file to a task? This does not start processing.')) return;
        api('apply', { method: 'POST', body: JSON.stringify({ revision: state.revision, acknowledge_approximate: approximate }) }).then(function (result) {
            state.appliedTaskId = result.task_id;
            ui.submitPanel.hidden = result.submittable === false;
            ui.computeConfirm.checked = false;
            ui.applyResult.textContent = state.appliedTaskId === taskId ? 'GCP file applied to this uncommitted task.' : 'A new private task was prepared from the original images. Original results remain available.';
            showNotice(result.submittable === false ? 'GCP file was already applied to a submitted task. Open it from the dashboard to monitor it.' : 'GCP file applied. Review the compute cost before submitting.');
        }).catch(fail);
    }

    function submitTask() {
        if (!state.appliedTaskId) { showNotice('Apply a saved draft first.', 'warning'); return; }
        if (!ui.computeConfirm.checked) { showNotice('Confirm the processing cost first.', 'warning'); return; }
        if (!window.confirm('Submit this task for processing now?')) return;
        var url = '/api/projects/' + encodeURIComponent(state.task.project) + '/tasks/' + encodeURIComponent(state.appliedTaskId) + '/commit/';
        var csrf = cookie('csrftoken');
        fetch(url, { method: 'POST', credentials: 'same-origin', headers: csrf ? { 'X-CSRFToken': csrf } : {} }).then(function (response) {
            if (!response.ok) return response.text().then(function (body) { throw new Error(body); });
            return response.json();
        }).then(function () {
            ui.submitPanel.hidden = true;
            showNotice('Processing submitted. Open the task from the dashboard to monitor it.');
        }).catch(fail);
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
            state.hasOrthophoto = !!result.has_orthophoto;
            ui.heightRow.hidden = !state.hasDsm;
            ui.orthoRow.hidden = !state.hasOrthophoto;
            if (!state.hasOrthophoto) { ui.orthoToggle.checked = false; state.showOrthophoto = false; }
            ui.crs.value = state.draft.crs;
            ui.csvCrs.value = state.draft.crs;
            ui.verticalDatum.value = state.draft.vertical_datum;
            ui.zUnits.value = state.draft.z_units;
            ui.subtitle.textContent = (result.task_name || 'Task') + ' · ' + state.images.length + ' images';
            ui.mode.textContent = result.mode === 'refine' ? 'Refine mode' : 'Fresh mode';
            var first = state.images.map(gpsOf).find(function (gps) { return !!gps; });
            if (first) state.mapCenter = first;
            resetForm(); renderMap();
            if (state.draft.points.length) selectPoint(0);
            if (!state.images.length) showNotice('No task images are available yet.', 'warning');
        }).catch(fail);
    }

    ui.addPoint.addEventListener('click', addOrUpdatePoint);
    $('gcp-new-point').addEventListener('click', resetForm);
    $('gcp-preview').addEventListener('click', previewSurvey);
    ui.sampleHeight.addEventListener('click', sampleHeight);
    ui.imageQuery.addEventListener('input', manualMatches);
    $('gcp-add-image').addEventListener('click', manualMatches);
    $('gcp-save').addEventListener('click', saveDraft);
    $('gcp-export').addEventListener('click', exportFile);
    $('gcp-apply').addEventListener('click', applyDraft);
    $('gcp-submit').addEventListener('click', submitTask);
    ui.basemap.addEventListener('change', renderMap);
    ui.orthoToggle.addEventListener('change', function () {
        state.showOrthophoto = state.hasOrthophoto && ui.orthoToggle.checked;
        renderMap();
        if (state.showOrthophoto) showNotice('Task orthophoto shown for comparison. Hide it before choosing an external map coordinate.', 'warning');
    });
    $('gcp-zoom-in').addEventListener('click', function () { state.mapZoom = Math.min(20, state.mapZoom + 1); renderMap(); });
    $('gcp-zoom-out').addEventListener('click', function () { state.mapZoom = Math.max(2, state.mapZoom - 1); renderMap(); });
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
    window.addEventListener('resize', renderMap);
    window.addEventListener('beforeunload', function (event) {
        if (!state.dirty) return;
        event.preventDefault();
        event.returnValue = '';
    });
    loadState();
}());
