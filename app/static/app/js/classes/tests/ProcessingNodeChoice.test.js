import ProcessingNodeChoice from '../ProcessingNodeChoice';

const tapis = [{name: 'tapis-allocation', value: 'BCS26030'}];
const node = (id, fields = {}) => ({id, key: id, enabled: true, queue_count: 0, options: [], default: false, ...fields});

describe('ProcessingNodeChoice (fork UX-04, setup-3)', () => {
  const choose = ProcessingNodeChoice.choose;

  it('starts on the registered ClusterODX (the default node)', () => {
    const nodes = [node(1, {options: tapis}), node(2, {default: true, queue_count: 5})];
    expect(choose(nodes)).toBe(2);
  });

  it('prefers a Tapis node over a plain one, even with a longer queue', () => {
    expect(choose([node(1), node(2, {options: tapis, queue_count: 3})])).toBe(2);
  });

  it('breaks ties by queue, then node ID, never at random', () => {
    const nodes = [node(5, {options: tapis}), node(3, {options: tapis}), node(4, {options: tapis, queue_count: 0})];
    for (let i = 0; i < 20; i++) expect(choose(nodes)).toBe(3);
    expect(choose([node(9, {queue_count: 2}), node(8, {queue_count: 1})])).toBe(8);
  });

  it('skips offline nodes, and returns null when none is online', () => {
    expect(choose([node(1, {default: true, enabled: false}), node(2)])).toBe(2);
    expect(choose([node(1, {enabled: false})])).toBe(null);
  });

  it("keeps a task's own node when editing, over the registered ClusterODX", () => {
    const nodes = [node(1, {options: tapis}), node(2, {default: true})];
    expect(choose(nodes, {task: {processing_node: 1, auto_processing_node: false}})).toBe(1);
  });

  it("keeps a task's chosen node, even when it is offline", () => {
    const nodes = [node(1, {enabled: false}), node(2, {default: true})];
    expect(choose(nodes, {task: {processing_node: 1, auto_processing_node: false}})).toBe(1);
  });

  it("keeps an automatic task's node while it is online, and otherwise uses the default", () => {
    const nodes = [node(1, {options: tapis}), node(2, {default: true})];
    expect(choose(nodes, {task: {processing_node: 1, auto_processing_node: true}})).toBe(1);
    nodes[0].enabled = false;
    expect(choose(nodes, {task: {processing_node: 1, auto_processing_node: true}})).toBe(2);
  });

  it('starts a new task on the registered ClusterODX even if another node was used last', () => {
    expect(choose([node(1, {default: true}), node(2)], {selectedNode: 2})).toBe(1);
  });

  it('uses the last-used node when no ClusterODX is registered or online', () => {
    expect(choose([node(1), node(2)], {selectedNode: 2})).toBe(2);
    expect(choose([node(1, {default: true, enabled: false}), node(2), node(3)], {selectedNode: 3})).toBe(3);
  });

  it('ignores a passed-in node that is "auto", unknown or offline', () => {
    const nodes = [node(1), node(2, {options: tapis, queue_count: 4}), node(3, {enabled: false})];
    for (const selectedNode of ['auto', 99, 3]) expect(choose(nodes, {selectedNode})).toBe(2);
  });

  it("falls back to the order when a task's node is no longer listed", () => {
    const nodes = [node(1), node(2, {options: tapis})];
    expect(choose(nodes, {task: {processing_node: 7, auto_processing_node: false}})).toBe(2);
  });

  it('recognises Tapis nodes as Task.has_tapis_node() does', () => {
    expect(ProcessingNodeChoice.isTapisNode(node(1, {options: tapis}))).toBe(true);
    expect(ProcessingNodeChoice.isTapisNode(node(1, {options: [{name: 'tapis-queue'}]}))).toBe(false);
    expect(ProcessingNodeChoice.isTapisNode(node(1, {options: null}))).toBe(false);
  });
});
