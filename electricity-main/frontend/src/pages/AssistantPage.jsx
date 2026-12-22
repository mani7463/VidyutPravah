import React from "react";

/**
 * Placeholder screen for the Evidence-Backed AI Assistant (orchestrated via Main API).
 * Connected to Main API POST /api/v1/assistant/ask and POST /api/v1/assistant/approvals.
 */
export function AssistantPage() {
  return (
    <section className="panel view-anim">
      <div className="panel-header">
        <div className="panel-title-wrap">
          <div>
            <h2>AI Distribution Assistant</h2>
            <p>
              Displays separate verified facts, model predictions, cited RAG passages,
              warnings, and human-review status via{" "}
              <code>POST /api/v1/assistant/ask</code>.
            </p>
          </div>
        </div>
      </div>
      <div className="panel-body">
        <p style={{ color: "var(--slate-600)" }}>
          Environment scaffold ready. Currently decoupled from Agent (:8001) and RAG
          (:8002) services via mock fixtures until those repositories are attached.
        </p>
      </div>
    </section>
  );
}
