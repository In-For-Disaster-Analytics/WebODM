// Map type buttons and fallbacks for the 2D map view (WS1.4, view-8 and view-12).
import { _ } from './gettext';

// Surface and Terrain get their own icons and short labels. The labels are always visible:
// upstream hides them below the "md" breakpoint, which left two identical icons.
export function mapTypeButtons(isThermal){
  return [
    {
      label: _("Orthophoto"),
      type: "orthophoto",
      icon: "far fa-image"
    },
    {
      label: isThermal ? _("Thermal") : _("Plant Health"),
      type: "plant",
      icon: isThermal ? "fa fa-thermometer-half" : "fa fa-seedling"
    },
    {
      label: _("Surface"),
      title: _("Surface model (DSM): the height of the ground and everything on it"),
      type: "dsm",
      icon: "fa fa-layer-group"
    },
    {
      label: _("Terrain"),
      title: _("Terrain model (DTM): the height of the bare ground"),
      type: "dtm",
      icon: "fa fa-mountain"
    }
  ];
}

// The requested type when this task has no tiles of it ("" when it is "auto" or available).
export function missingMapType(requested, hasTilesOfType){
  if (!requested || requested === "auto") return "";
  return hasTilesOfType(requested) ? "" : requested;
}

export function mapTypeLabel(type, isThermal){
  const button = mapTypeButtons(isThermal).find(b => b.type === type);
  return button ? button.label : type;
}
