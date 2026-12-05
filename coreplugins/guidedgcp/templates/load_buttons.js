{% load i18n %}{% trans 'Guided GCPs' as gcp_label %}// Fork (gcp-5, gcp-7): the entry button is offered only where Guided GCPs can finish
// (a new task, or a completed one) and only to people who may change the project.
// The dashboard's task data does not say who may edit, so ask the project once
// per page and share the answer between its tasks.
PluginsAPI.Dashboard.addTaskActionButton(function(args) {
    var COMPLETED = 40;
    var task = args.task;
    if (!task || !task.id || !task.images_count || task.pending_action) return;
    var isNew = task.status === null && task.partial === true;
    var isCompleted = task.status === COMPLETED && !task.partial;
    if (!isNew && !isCompleted) return;

    window.guidedGcpProjectAccess = window.guidedGcpProjectAccess || {};
    var access = window.guidedGcpProjectAccess;
    var lookup = function(projectId) {
        if (!access[projectId]) {
            access[projectId] = fetch('/api/projects/' + encodeURIComponent(projectId) + '/', {credentials: 'same-origin'})
                .then(function(response) { return response.ok ? response.json() : {}; })
                .then(function(project) { return (project.permissions || []).indexOf('change') !== -1; })
                .catch(function() { return false; });
        }
        return access[projectId];
    };

    class GuidedGcpButton extends React.Component {
        constructor(props) {
            super(props);
            this.state = {allowed: false};
        }
        componentDidMount() {
            this.mounted = true;
            lookup(task.project).then(function(allowed) {
                if (this.mounted) this.setState({allowed: allowed});
            }.bind(this));
        }
        componentWillUnmount() {
            this.mounted = false;
        }
        render() {
            if (!this.state.allowed) return null;
            return React.createElement('a', {
                className: 'btn btn-primary btn-sm',
                href: '/plugins/guidedgcp/task/' + encodeURIComponent(task.id) + '/'
            }, React.createElement('i', {className: 'fa fa-map-marker-alt fa-fw'}), ' {{ gcp_label|escapejs }}');
        }
    }
    return React.createElement(GuidedGcpButton);
});
