import React, { useCallback, useEffect, useState } from "react";
import { COMPLAINT_CATEGORIES, COMPLAINT_LANGUAGES } from "../constants/config";
import { MainApiService } from "../services/mainApiService";
import { KnowledgeAnswerCard } from "../components/rag/KnowledgeAnswerCard";
import {
  BoltIcon,
  CheckCircleIcon,
  ClockIcon,
  InboxIcon,
  PlusIcon,
} from "../components/Icons";

function statusStyle(status = "") {
  const s = status.toUpperCase();
  if (s === "RESOLVED") return { bg: "#dcfce7", color: "#166534" };
  if (s === "IN_PROGRESS") return { bg: "#e0f2fe", color: "#075985" };
  if (s === "UNDER_REVIEW") return { bg: "#fef3c7", color: "#92400e" };
  return { bg: "#e0f2fe", color: "#0369a1" };
}

function fmtTime(iso) {
  if (!iso) return "—";
  return iso.replace("T", " ").slice(0, 16);
}

/**
 * Consumer Portal — clean, balanced layout with NO map and NO voice bot.
 * Preserves live PostgreSQL complaints & text-based AI Knowledge Assistant.
 */
export function CustomerDashboard({ user, activeTab = "complaints", onToast }) {
  const [profile, setProfile] = useState(user);
  const [complaints, setComplaints] = useState([]);
  const [loadingList, setLoadingList] = useState(true);
  const [category, setCategory] = useState("LOW_VOLTAGE");
  const [language, setLanguage] = useState("English");
  const [landmark, setLandmark] = useState("");
  const [complaintText, setComplaintText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [lastResult, setLastResult] = useState(null);
  const [errorMsg, setErrorMsg] = useState("");

  // Text-based AI Knowledge Assistant state
  const [aiQuestion, setAiQuestion] = useState("");
  const [aiAskedQuestion, setAiAskedQuestion] = useState("");
  const [aiResult, setAiResult] = useState(null);
  const [aiLoading, setAiLoading] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const [me, list] = await Promise.all([
        MainApiService.getMyProfile(),
        MainApiService.getMyComplaints(),
      ]);
      setProfile(me);
      setComplaints(Array.isArray(list) ? list : []);
    } catch (err) {
      onToast?.(err.message || "Failed to load consumer data.", "error");
    } finally {
      setLoadingList(false);
    }
  }, [onToast]);

  useEffect(() => {
    loadData();
    const timer = setInterval(loadData, 15000);
    return () => clearInterval(timer);
  }, [loadData]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setErrorMsg("");
    if (complaintText.trim().length < 5) {
      setErrorMsg("Please describe the issue (at least 5 characters).");
      return;
    }
    setSubmitting(true);
    try {
      const saved = await MainApiService.submitComplaint({
        service_number: profile.service_number,
        category,
        language,
        landmark: landmark.trim() || undefined,
        complaint_text: complaintText.trim(),
      });
      setLastResult(saved);
      setComplaintText("");
      setLandmark("");
      await loadData();
      onToast?.(`Complaint ${saved.complaint_id} submitted successfully.`, "success");
    } catch (err) {
      setErrorMsg(err.message || "Could not submit complaint.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleAskAssistant = async (e) => {
    e.preventDefault();
    const q = aiQuestion.trim();
    if (q.length < 3) {
      onToast?.("Please enter at least 3 characters.", "error");
      return;
    }
    setAiLoading(true);
    setAiAskedQuestion(q);
    try {
      const res = await MainApiService.askKnowledge({ question: q, top_k: 5 });
      setAiResult(res);
    } catch {
      setAiResult({
        answer_markdown:
          "The assistant is temporarily unavailable. Please try again shortly or submit a complaint for staff review.",
        answer_mode: "unavailable",
        evidence_available: false,
        notices: ["No guidance was generated because the knowledge service could not be reached."],
        sources: [],
      });
    } finally {
      setAiLoading(false);
    }
  };

  const activeList = complaints.filter((c) => (c.status || "").toUpperCase() !== "RESOLVED");
  const resolvedList = complaints.filter((c) => (c.status || "").toUpperCase() === "RESOLVED");

  return (
    <div className="view-anim">
      <section className="hero-card">
        <div className="hero-top">
          <div>
            <h1>Welcome, {profile.name || profile.service_number}</h1>
            <p className="hero-sub">
              Submit electricity complaints in English, Telugu, or Romanized Telugu and track live progress updates.
            </p>
          </div>
          <span
            className="role-chip"
            style={{ background: "rgba(255,255,255,0.14)", borderColor: "rgba(255,255,255,0.28)" }}
          >
            <BoltIcon size={18} /> {profile.connection_status || "ACTIVE"}
          </span>
        </div>

        <div className="hero-meta-grid">
          <div className="meta-item">
            <span className="meta-label">Service Number</span>
            <span className="meta-value">{profile.service_number}</span>
          </div>
          <div className="meta-item">
            <span className="meta-label">Assigned Feeder / Transformer</span>
            <span className="meta-value">
              {profile.feeder_id || "—"} / {profile.transformer_id || "—"}
            </span>
          </div>
          <div className="meta-item">
            <span className="meta-label">Zone / Substation</span>
            <span className="meta-value">
              {profile.area || "—"} ({profile.substation_id || "—"})
            </span>
          </div>
          <div className="meta-item">
            <span className="meta-label">Sanctioned Load</span>
            <span className="meta-value">
              {profile.sanctioned_load_kw ?? "—"} kW ({profile.consumer_category || "Consumer"})
            </span>
          </div>
        </div>
      </section>

      {activeTab === "complaints" && (
        <>
          <section className="stats-grid cols-4" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))" }}>
            <div className="stat-card">
              <div>
                <div className="stat-label">Total Complaints</div>
                <div className="stat-value">{complaints.length}</div>
                <div className="stat-hint">All-time service records</div>
              </div>
              <div className="stat-icon blue"><BoltIcon /></div>
            </div>
            <div className="stat-card">
              <div>
                <div className="stat-label">Active / Pending</div>
                <div className="stat-value">{activeList.length}</div>
                <div className="stat-hint">Awaiting resolution</div>
              </div>
              <div className="stat-icon amber"><ClockIcon /></div>
            </div>
            <div className="stat-card">
              <div>
                <div className="stat-label">Resolved</div>
                <div className="stat-value">{resolvedList.length}</div>
                <div className="stat-hint">Closed by field team</div>
              </div>
              <div className="stat-icon green"><CheckCircleIcon /></div>
            </div>
          </section>

          <section className="panel">
            <div className="panel-header">
              <div className="panel-title-wrap">
                <div className="panel-icon"><PlusIcon size={18} /></div>
                <div>
                  <h2>File a Complaint</h2>
                  <p>Stored securely in PostgreSQL and reviewed by authorized utility staff.</p>
                </div>
              </div>
              <button type="button" className="btn btn-secondary btn-sm" onClick={loadData}>
                Refresh Status
              </button>
            </div>

            <div className="panel-body vp-clean-form">
              {errorMsg && <div className="banner error visible">{errorMsg}</div>}

              {lastResult && (
                <div className="banner success visible" style={{ display: "block" }}>
                  <div>
                    <strong>Submitted {lastResult.complaint_id}</strong> — Status:{" "}
                    <strong>{lastResult.status}</strong> · Priority:{" "}
                    <strong>{lastResult.priority}</strong>
                  </div>
                  {lastResult.rag_context?.citations?.length > 0 && (
                    <details style={{ marginTop: 8, fontSize: "0.82rem" }}>
                      <summary style={{ cursor: "pointer", fontWeight: 700 }}>
                        View Referenced Guidance ({lastResult.rag_context.citations.length})
                      </summary>
                      <ul style={{ margin: "6px 0 0 18px" }}>
                        {lastResult.rag_context.citations.slice(0, 3).map((cit, i) => (
                          <li key={i}>
                            {(cit.document_name || "Guidance Document")
                              .replace(/\.(pdf|md|docx|txt)$/i, "")
                              .replace(/^PS\d+-DOC-\d+[_-]?/i, "")
                              .replace(/[_-]+/g, " ")}{" "}
                            — Page {cit.page_number ?? "—"} (
                            {(cit.section || "General").replace(/\[(?:R|P)\]/g, "").trim()})
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                </div>
              )}

              <form onSubmit={handleSubmit} noValidate>
                <div className="form-grid-2">
                  <div className="form-group">
                    <label>Category *</label>
                    <select className="control" value={category} onChange={(e) => setCategory(e.target.value)}>
                      {COMPLAINT_CATEGORIES.map((c) => (
                        <option key={c} value={c}>{c.replace(/_/g, " ")}</option>
                      ))}
                    </select>
                  </div>
                  <div className="form-group">
                    <label>Language *</label>
                    <select className="control" value={language} onChange={(e) => setLanguage(e.target.value)}>
                      {COMPLAINT_LANGUAGES.map((l) => (
                        <option key={l} value={l}>{l}</option>
                      ))}
                    </select>
                  </div>
                  <div className="form-group form-grid-full">
                    <label>Landmark / Street (Optional)</label>
                    <input
                      className="control"
                      placeholder="e.g. Near Old Town Market"
                      value={landmark}
                      onChange={(e) => setLandmark(e.target.value)}
                    />
                  </div>
                  <div className="form-group form-grid-full">
                    <label>Complaint Description *</label>
                    <textarea
                      className="control"
                      rows={4}
                      placeholder="Describe the issue clearly (e.g. 'Low voltage near market' or 'Market daggara current ledu')..."
                      value={complaintText}
                      onChange={(e) => setComplaintText(e.target.value)}
                    />
                  </div>
                </div>
                <div className="form-actions">
                  <button type="submit" className="btn btn-primary" disabled={submitting}>
                    <BoltIcon size={18} />
                    {submitting ? "Submitting..." : "Submit Complaint"}
                  </button>
                </div>
              </form>
            </div>
          </section>

          <div className="tables-stack">
            <section className="panel">
              <div className="panel-header">
                <div className="panel-title-wrap">
                  <div className="panel-icon"><ClockIcon size={20} /></div>
                  <div>
                    <h2>Active Complaints</h2>
                    <p>Auto-refreshes every 15 seconds with live progress updates.</p>
                  </div>
                </div>
                <span className="count-pill">{activeList.length} Active</span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Complaint ID</th>
                      <th>Category / Language</th>
                      <th>Description</th>
                      <th>Asset</th>
                      <th>Reported</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {loadingList ? (
                      <tr><td colSpan={6} style={{ textAlign: "center", padding: 20 }}>Loading complaints...</td></tr>
                    ) : activeList.length > 0 ? (
                      activeList.map((c) => {
                        const bc = statusStyle(c.status);
                        return (
                          <tr key={c.complaint_id}>
                            <td className="id-cell">{c.complaint_id}</td>
                            <td>
                              <strong>{c.category}</strong>
                              <span className="sub-text">{c.language} · {c.priority}</span>
                            </td>
                            <td className="desc-cell">
                              {c.complaint_text}
                              {c.landmark && <span className="sub-text">{c.landmark}</span>}
                            </td>
                            <td style={{ whiteSpace: "nowrap" }}>
                              {c.feeder_id || "—"}
                              <span className="sub-text">{c.transformer_id || "—"}</span>
                            </td>
                            <td style={{ whiteSpace: "nowrap" }}>{fmtTime(c.reported_at_ist)}</td>
                            <td>
                              <span className="status-badge" style={{ background: bc.bg, color: bc.color }}>
                                {c.status}
                              </span>
                            </td>
                          </tr>
                        );
                      })
                    ) : (
                      <tr>
                        <td colSpan={6}>
                          <div className="empty-state">
                            <InboxIcon />
                            <div>No active complaints for {profile.service_number}.</div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div className="panel-title-wrap">
                  <div className="panel-icon" style={{ background: "#dcfce7", color: "#15803d" }}>
                    <CheckCircleIcon size={20} />
                  </div>
                  <div>
                    <h2>Resolved Complaints</h2>
                    <p>Previously completed complaints verified by utility staff.</p>
                  </div>
                </div>
                <span className="count-pill" style={{ background: "#dcfce7", color: "#166534" }}>
                  {resolvedList.length} Resolved
                </span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Complaint ID</th>
                      <th>Category</th>
                      <th>Description</th>
                      <th>Resolved At</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {resolvedList.length > 0 ? (
                      resolvedList.map((c) => (
                        <tr key={c.complaint_id}>
                          <td className="id-cell">{c.complaint_id}</td>
                          <td>{c.category}</td>
                          <td className="desc-cell">{c.complaint_text}</td>
                          <td>{fmtTime(c.resolved_at_ist || c.updated_at_ist)}</td>
                          <td><span className="status-badge status-resolved">{c.status}</span></td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={5}>
                          <div className="empty-state">
                            <InboxIcon />
                            <div>No resolved complaints yet.</div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </>
      )}

      {activeTab === "assistant" && (
        <section className="panel">
          <div className="panel-header">
            <div className="panel-title-wrap">
              <div className="panel-icon"><BoltIcon size={20} /></div>
              <div>
                <h2>AI Service Assistant</h2>
                <p>Ask text questions about power outages, voltage issues, safety precautions, or consumer guidelines in English, Telugu, or Romanized Telugu.</p>
              </div>
            </div>
          </div>

          <div className="panel-body" style={{ display: "grid", gap: 16 }}>
            <form onSubmit={handleAskAssistant} style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              <input
                className="control"
                style={{ flex: 1, minWidth: 260 }}
                value={aiQuestion}
                onChange={(e) => setAiQuestion(e.target.value)}
                placeholder="e.g. What safety precautions apply during low voltage or a transformer fault?"
              />
              <button type="submit" className="btn btn-primary" disabled={aiLoading}>
                {aiLoading ? "Checking Guidance..." : "Ask Assistant"}
              </button>
            </form>

            {aiResult ? (
              <KnowledgeAnswerCard result={aiResult} question={aiAskedQuestion} />
            ) : (
              <div style={{ padding: 20, borderRadius: 12, background: "#f0fdfa", border: "1px solid #ccfbf1", color: "#0f766e", fontSize: "0.88rem" }}>
                Enter a question above to receive formatted, evidence-grounded guidance with expandable source references.
              </div>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
