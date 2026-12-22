import React from "react";
import { GridMap } from "./GridMap";

/**
 * Backward-compatible wrapper around GridMap for complaint-focused views.
 */
export function ComplaintMap({
  complaints = [],
  substations = [],
  transformers = [],
  focusedComplaintId = null,
  onSelectComplaint = null,
  height = 400,
}) {
  return (
    <GridMap
      title="Complaints & Grid Live Map — Kurnool, AP"
      subtitle={`Real Leaflet / OpenStreetMap tiles with ${complaints.length} complaints pinned from PostgreSQL.`}
      substations={substations}
      transformers={transformers}
      complaints={complaints}
      focusedId={focusedComplaintId}
      onSelectComplaint={onSelectComplaint}
      height={height}
    />
  );
}
