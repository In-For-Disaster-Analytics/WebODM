// Wording for the 3D view when something is missing or fails to load (WS1.4, view-8 and view-14).
import { _, interpolate } from './gettext';

// A load callback can hand back an Error, a string or a progress event. React cannot render
// an object, so everything shown to the user goes through here first.
export function loadErrorText(err){
  if (!err) return "";
  if (typeof err === "string") return err;
  if (err.message) return String(err.message);
  return "";
}

export function pointCloudFailureMessage(){
  return _("The point cloud could not be loaded. Reload the page to try again. If it keeps failing, process the task again.");
}

export function texturedModelFailureMessage(err){
  const detail = loadErrorText(err);
  const base = _("The textured model could not be loaded. The point cloud is still available. Reload the page to try again.");
  return detail ? `${base} (${detail})` : base;
}

export function texturedModelMissingLabel(){
  return _("Textured model: not produced");
}

export function texturedModelMissingTitle(){
  return _("This task did not produce a textured model, for example because it was processed in split-merge mode.");
}

// A notice for a link that asks for a view this task cannot show ("" when nothing is missing).
export function missingModelNotice(requested, { hasTexturedModel, hasSplats }){
  if (requested === "mesh" && !hasTexturedModel){
    return _("This task has no textured model, so the point cloud is shown instead.");
  }
  if (requested === "splats" && !hasSplats){
    return _("This task has no splats, so the point cloud is shown instead.");
  }
  return "";
}

export function missingMapNotice(requestedLabel, shownLabel){
  return interpolate(_("%(requested)s is not available for this task, so %(shown)s is shown instead."),
    { requested: requestedLabel, shown: shownLabel });
}
