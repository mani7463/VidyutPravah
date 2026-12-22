import React from "react";

/**
 * Placeholder screen for Substations, Feeders, and Distribution Transformers inventory.
 * Connected to Main API GET /api/v1/assets and GET /api/v1/assets/{id}.
 */
export function AssetsPage() {
  return (
    <section className="panel view-anim">
      <div className="panel-header">
        <div className="panel-title-wrap">
          <div>
            <h2>Network Assets &amp; Health</h2>
            <p>
              Canonical substations, feeders, and transformers with rated capacity,
              power-factor metadata, and risk evidence via{" "}
              <code>GET /api/v1/assets</code>.
            </p>
          </div>
        </div>
      </div>
      <div className="panel-body">
        <p style={{ color: "var(--slate-600)" }}>
          Environment scaffold ready. Import the 35 synthetic CSVs into PostgreSQL to
          populate 8 feeders, 24 transformers, and 4 substations.
        </p>
      </div>
    </section>
  );
}
