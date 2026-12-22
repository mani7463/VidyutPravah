import React from "react";

/**
 * Placeholder screen for Outage Verification & Field Evidence Tracking.
 * Connected to Main API GET /api/v1/outages and POST /api/v1/outages/{id}/approve-restoration.
 */
export function OutagesPage() {
  return (
    <section className="panel view-anim">
      <div className="panel-header">
        <div className="panel-title-wrap">
          <div>
            <h2>Outages &amp; Field Verification</h2>
            <p>
              Distinguishes reported, suspected, confirmed, pending restoration, and
              authorized restoration-confirmed events via{" "}
              <code>GET /api/v1/outages</code>.
            </p>
          </div>
        </div>
      </div>
      <div className="panel-body">
        <p style={{ color: "var(--slate-600)" }}>
          Environment scaffold ready. Restoration confirmation strictly requires
          matching authorized field evidence and human approval.
        </p>
      </div>
    </section>
  );
}
