import React from "react";

/**
 * Placeholder screen for 24h / 7d / 30d Demand Forecasting & What-If analysis.
 * Connected to Main API POST /api/v1/forecasts and POST /api/v1/forecasts/what-if.
 */
export function ForecastPage() {
  return (
    <section className="panel view-anim">
      <div className="panel-header">
        <div className="panel-title-wrap">
          <div>
            <h2>Demand Forecasting &amp; Overload Risk</h2>
            <p>
              24-hour, 7-day, and 30-day load predictions with P10/P50/P90 uncertainty
              bands and what-if simulation via <code>POST /api/v1/forecasts</code>.
            </p>
          </div>
        </div>
      </div>
      <div className="panel-body">
        <p style={{ color: "var(--slate-600)" }}>
          Environment scaffold ready. Connect the Agent service (or run with{" "}
          <code>USE_MOCK_SERVICES=true</code>) to render live forecasts.
        </p>
      </div>
    </section>
  );
}
