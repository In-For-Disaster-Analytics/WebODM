// Fork (UX-04, setup-3): the processing node the task form starts on.
// Upstream started a new task on the last node used in this browser, or, with none
// ("auto", which names no node), on the first node in the API's list; an edit of a task
// with automatic node choice picked at random among the shortest queues. Either way a
// task could land on a plain node (node-odx-1), which drops the Compute step.
// The order here is fixed:
//   1. when editing, the task's own node;
//   2. the registered ClusterODX (WO_CLUSTERODM_URL; `default` in the node API), so new
//      tasks start there (Will, 2026-12-04);
//   3. the node the caller passed in (the last one used in this browser);
//   4. Tapis nodes, as Task.has_tapis_node() tells them apart;
//   5. the shortest queue, with the node ID breaking ties.
// Steps 1 to 3 apply only to a node that is listed (and online, unless the user chose it).

const isTapisNode = node => !!(node && Array.isArray(node.options) &&
  node.options.some(opt => opt && opt.name === "tapis-allocation"));

const byQueueThenId = (a, b) => (a.queue_count - b.queue_count) || (a.id - b.id);

export default {
  isTapisNode,

  // nodes: the form's node list ({key, id, enabled, default, queue_count, options}).
  // Returns the key to select, or null when no node is enabled.
  choose(nodes, {task = null, selectedNode = null} = {}){
    const enabled = nodes.filter(n => n.enabled);
    const listed = (list, key) => list.some(n => n.key == key);

    if (task && task.processing_node){
      // A node the user chose stays chosen, as upstream, even while offline. An
      // automatic one is kept while it is online, so a restart goes back to the same system.
      if (!task.auto_processing_node && listed(nodes, task.processing_node)) return task.processing_node;
      if (listed(enabled, task.processing_node)) return task.processing_node;
    }

    if (enabled.length === 0) return null;
    const registered = enabled.find(n => n.default);
    if (registered) return registered.key;
    if (!task && selectedNode && listed(enabled, selectedNode)) return selectedNode;
    const node = enabled.filter(isTapisNode).sort(byQueueThenId)[0] ||
      enabled.slice().sort(byQueueThenId)[0];
    return node.key;
  }
};
