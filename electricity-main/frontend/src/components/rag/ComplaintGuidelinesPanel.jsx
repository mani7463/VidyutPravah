import React, { useCallback, useEffect, useState } from "react";
import { MainApiService } from "../../services/mainApiService";

const MODE_META = {
  llm: { label: "AI Answer (Evidence-Grounded)", bg: "#dcfce7", color: "#166534" },
  grounded_summary: { label: "Document-Grounded Summary", bg: "#e0f2fe", color: "#075985" },
  insufficient_evidence: { label: "Insufficient Evidence", bg: "#fef3c7", color: "#92400e" },
  unavailable: { label: "Service Unavailable", bg: "#fee2e2", color: "#b91c1c" },
};

function fmtTime(iso) {
  if (!iso) return "";
  return String(iso).replace("T", " ").slice(0, 16) + " UTC";
}

/**
 * Collapsible RAG Recommended Guidelines accordion body.
 * Automatically fetches authorized guidelines from the backend when mounted.
 * Never exposes raw JSON, chunk IDs, embeddings, similarity scores, or debug metadata.
 */
export function ComplaintGuidelinesPanel({ complaintId, onToast }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [citationsOpen, setCitationsOpen] = useState(false);
  const [obsText, setObsText] = useState("");
  const [savingObs, setSavingObs] = useState(false);

  const loadGuidelines = useCallback(async () => {
    setLoading(true);
    setErrorMsg("");
    try {
      const res = await MainApiService.getComplaintGuidelines(complaintId);
      setData(res);
    } catch (err) {
      setErrorMsg(err?.message || "Unable to load guidelines for this complaint.");
    } finally {
      setLoading(false);
    }
  }, [complaintId]);

  useEffect(() => {
    loadGuidelines();
  }, [loadGuidelines]);

  const handleRefresh = async () => {
    setRefreshing(true);
    setErrorMsg("");
    try {
      const res = await MainApiService.refreshComplaintGuidelines(complaintId);
      setData(res);
      onToast?.(`Guidelines refreshed for ${complaintId}.`, "success");
    } catch (err) {
      const msg = err?.message || "Failed to refresh guidelines.";
      setErrorMsg(msg);
      onToast?.(msg, "error");
    } finally {
      setRefreshing(false);
    }
  };

  const handleAddObservation = async (e) => {
    e.preventDefault();
    const text = obsText.trim();
    if (text.length < 3) {
      onToast?.("Enter at least 3 characters for the field observation.", "error");
      return;
    }
    setSavingObs(true);
    try {
      const res = await MainApiService.addComplaintObservation(complaintId, text);
      setData((prev) =>
        prev ? { ...prev, field_observations: res.field_observations || [] } : prev
      );
      setObsText("");
      onToast?.("Field observation recorded (unverified; restoration not auto-confirmed).", "success");
    } catch (err) {
      onToast?.(err?.message || "Could not save field observation.", "error");
    } finally {
      setSavingObs(false);
    }
  };

  if (loading) {
    return (
      <div className="vp-guide-box" role="status" aria-live="polite">
        <div className="vp-guide-loading">Retrieving complaint-specific RAG inspection guidelines…</div>
      </div>
    );
  }

  if (errorMsg) {
    return (
      <div className="vp-guide-box">
        <div className="vp-guide-alert error">
          <strong>Guidelines Unavailable:</strong> {errorMsg}
        </div>
        <button type="button" className="btn btn-secondary btn-sm" onClick={loadGuidelines}>
          Retry
        </button>
      </div>
    );
  }

  if (!data) return null;

  const modeMeta = MODE_META[data.answer_mode] || MODE_META.grounded_summary;
  const sources = Array.isArray(data.sources) ? data.sources : [];
  const notices = Array.isArray(data.notices) ? data.notices : [];
  const observations = Array.isArray(data.field_observations) ? data.field_observations : [];
  const priorities = Array.isArray(data.inspection_priorities) ? data.inspection_priorities : [];
  const causes = Array.isArray(data.possible_causes) ? data.possible_causes : [];
  const safety = Array.isArray(data.safety_precautions) ? data.safety_precautions : [];
  const verification = Array.isArray(data.required_verification) ? data.required_verification : [];
  const escalation = Array.isArray(data.escalation_guidance) ? data.escalation_guidance : [];

  return (
    <div className="vp-guide-box" aria-label={`RAG Recommended Guidelines for ${complaintId}`}>
      <div className="vp-guide-header">
        <div>
          <div className="vp-guide-title">
            RAG Recommended Guidelines — <span>{complaintId}</span>
          </div>
          {data.query_summary && (
            <div className="vp-guide-subtitle">{data.query_summary}</div>
          )}
        </div>
        <div className="vp-guide-header-actions">
          <span
            className="vp-guide-pill"
            style={{ backgroundColor: modeMeta.bg, color: modeMeta.color }}
          >
            {modeMeta.label}
          </span>
          {data.verification_summary && (
            <span className="vp-guide-pill neutral">{data.verification_summary}</span>
          )}
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={refreshing}
            onClick={handleRefresh}
          >
            {refreshing ? "Refreshing…" : "Refresh Guidelines"}
          </button>
        </div>
      </div>

      {data.safety_disclaimer && (
        <div className="vp-guide-safety-banner" role="note">
          <strong>Safety &amp; Verification Notice:</strong> {data.safety_disclaimer}
        </div>
      )}

      {notices.length > 0 && (
        <div className="vp-guide-notices">
          {notices.map((n, idx) => (
            <div key={idx} className="vp-guide-notice-row">
              <span aria-hidden="true">ℹ</span>
              <span>{n}</span>
            </div>
          ))}
        </div>
      )}

      {!data.evidence_available ? (
        <div
          className={`vp-guide-alert ${data.answer_mode === "unavailable" ? "error" : "warn"}`}
        >
          <strong>
            {data.answer_mode === "unavailable"
              ? "RAG Service Temporarily Unavailable"
              : "Insufficient Evidence in Active Knowledge Base"}
          </strong>
          <p>{data.summary_markdown}</p>
        </div>
      ) : (
        <div className="vp-guide-grid">
          <section className="vp-guide-card">
            <h4>Inspection Priorities</h4>
            {priorities.length > 0 ? (
              <ul>
                {priorities.map((item, i) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            ) : (
              <p className="vp-guide-empty">No specific priority steps cited in retrieved passages.</p>
            )}
          </section>

          <section className="vp-guide-card warn-border">
            <div className="vp-guide-card-head">
              <h4>Possible Causes</h4>
              <span className="vp-guide-unverified-tag">
                {data.possible_causes_label || "Unverified — Field Inspection Required"}
              </span>
            </div>
            {causes.length > 0 ? (
              <ul>
                {causes.map((item, i) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            ) : (
              <p className="vp-guide-empty">No specific causes documented in retrieved evidence.</p>
            )}
          </section>

          <section className="vp-guide-card danger-border">
            <h4>Safety Precautions</h4>
            {safety.length > 0 ? (
              <ul>
                {safety.map((item, i) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            ) : (
              <p className="vp-guide-empty">Follow standard utility PPE and isolation safety SOPs.</p>
            )}
          </section>

          <section className="vp-guide-card">
            <h4>Required Field Verification</h4>
            {verification.length > 0 ? (
              <ul>
                {verification.map((item, i) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            ) : (
              <p className="vp-guide-empty">Document observations and readings before requesting review.</p>
            )}
          </section>

          <section className="vp-guide-card full-span">
            <h4>Escalation Recommendations</h4>
            {escalation.length > 0 ? (
              <ul>
                {escalation.map((item, i) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            ) : (
              <p className="vp-guide-empty">Escalate immediately to the assigned substation engineer if a hazard is observed.</p>
            )}
          </section>
        </div>
      )}

      {sources.length > 0 && (
        <div className="vp-guide-sources">
          <button
            type="button"
            className="vp-rag-sources-toggle"
            aria-expanded={citationsOpen}
            onClick={() => setCitationsOpen((v) => !v)}
          >
            <span>
              {citationsOpen ? "▾" : "▸"} Reference Citations ({sources.length})
            </span>
            <span className="vp-rag-sources-hint">
              {citationsOpen ? "Hide source references" : "Expand document titles, sections & pages"}
            </span>
          </button>

          {citationsOpen && (
            <ol className="vp-rag-sources-list">
              {sources.map((src) => (
                <li key={`${src.ref}-${src.title}-${src.page}`} className="vp-rag-source-item">
                  <div className="vp-rag-source-top">
                    <strong className="vp-rag-source-title">
                      [{src.ref}] {src.title}
                    </strong>
                    <span className="vp-rag-source-loc">
                      {src.page ? `Page ${src.page}` : "Document"}
                      {src.section ? ` · ${src.section}` : ""}
                    </span>
                  </div>
                  <div className="vp-rag-source-badges">
                    {src.category_label && (
                      <span className="vp-src-chip">{src.category_label}</span>
                    )}
                    {src.status_label && (
                      <span className="vp-src-chip muted">{src.status_label}</span>
                    )}
                    {src.rule_badge && (
                      <span className="vp-src-chip outline">{src.rule_badge}</span>
                    )}
                  </div>
                  {src.excerpt && <p className="vp-rag-source-excerpt">{src.excerpt}</p>}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}

      <div className="vp-guide-obs">
        <div className="vp-guide-obs-head">
          <h4>Field Observations (Unverified Log)</h4>
          <span className="vp-guide-obs-note">
            Saving observations or updating status does NOT confirm supply restoration.
          </span>
        </div>

        {observations.length > 0 && (
          <ul className="vp-guide-obs-list">
            {observations.map((obs, idx) => (
              <li key={idx}>
                <div className="vp-guide-obs-meta">
                  <strong>{obs.recorded_by}</strong> ({obs.role}) · {fmtTime(obs.recorded_at_utc)}
                  <span className="vp-src-chip muted">Unverified Observation</span>
                </div>
                <div>{obs.note}</div>
              </li>
            ))}
          </ul>
        )}

        <form onSubmit={handleAddObservation} className="vp-guide-obs-form">
          <input
            className="control"
            value={obsText}
            onChange={(e) => setObsText(e.target.value)}
            placeholder="Record field inspection findings (e.g. voltage reading, terminal condition)..."
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={savingObs}>
            {savingObs ? "Saving…" : "Save Observation"}
          </button>
        </form>
      </div>
    </div>
  );
}
