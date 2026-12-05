import { _, interpolate } from './gettext';

// Plain-language summary of ODM options for the task wizard's Review step (WS1.3, setup-5).
// Pure: [{name, value}] in, [{name, text}] out. Cluster internals are left out; options
// without a sentence of their own are shown as a readable name ("Min num features: 18000").

// Settings that wire the job to the cluster. A researcher cannot act on them.
const INTERNAL = ['sm-cluster', 'max-concurrency'];

const SENTENCES = {
  'split': o => interpolate(_("Split into %(n)s-image chunks"), { n: o.value }),
  'split-overlap': o => interpolate(_("Chunks overlap by %(m)s m"), { m: o.value }),
  'sm-no-align': () => _("Chunks are not re-aligned to each other before merging"),
  'pc-filter': o => interpolate(_("Point cloud noise filter: %(n)s"), { n: o.value }),
  'merge': o => interpolate(_("Merge step: %(what)s"), { what: o.value }),
  'crop': o => interpolate(_("Crop the outputs %(m)s m inside the survey edge"), { m: o.value }),
  'boundary': () => _("Process only inside a boundary you drew")
};

const isTrue = v => v === true || String(v).toLowerCase() === 'true';

const readable = name => {
  const words = String(name).replace(/[-_]+/g, ' ').trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
};

export function summarise(options){
  return (Array.isArray(options) ? options : [])
    .filter(o => o && typeof o.name === 'string' && INTERNAL.indexOf(o.name) === -1)
    .map(o => {
      if (SENTENCES[o.name]) return { name: o.name, text: SENTENCES[o.name](o) };
      if (isTrue(o.value)) return { name: o.name, text: readable(o.name) };
      return { name: o.name, text: readable(o.name) + ": " + o.value };
    });
}

// "ClusterODX (queue: 0)" -> "ClusterODX": the job queue count of the cluster is not
// something a researcher can use.
export function nodeLabel(label){
  return String(label || "").replace(/\s*\(queue:\s*\d+\)\s*$/, "");
}

const OptionSummary = { summarise, nodeLabel };

export default OptionSummary;
