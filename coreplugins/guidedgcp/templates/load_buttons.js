PluginsAPI.Dashboard.addTaskActionButton(function(args) {
    var task = args.task;
    if (!task || !task.id || !task.images_count) return;
    return React.createElement('a', {
        className: 'btn btn-default btn-sm',
        href: '/plugins/guidedgcp/task/' + encodeURIComponent(task.id) + '/'
    }, React.createElement('i', {className: 'fa fa-map-marker-alt fa-fw'}), ' Guided GCPs');
});
