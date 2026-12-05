// Fork (UX-17, view-5): a failed splat training run stays on the task card until dismissed.
// The dismissal is kept in this browser's localStorage, one key per run id: nothing is stored on
// the server, so another browser or user still sees the failure, and a reload keeps it hidden.
const key = runId => `splatFailureDismissed:${runId}`;

const storage = () => {
  try{ return window.localStorage; }catch(e){ return null; }
};

export default {
  isDismissed(runId){
    const store = storage();
    try{ return !!(store && store.getItem(key(runId))); }catch(e){ return false; }
  },

  dismiss(runId){
    const store = storage();
    try{ if (store) store.setItem(key(runId), "1"); }catch(e){ /* private mode: dismissed for this view only */ }
  }
};
