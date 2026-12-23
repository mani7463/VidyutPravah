import React, { useCallback, useEffect, useState } from "react";
import { COMPLAINT_STATUSES } from "../constants/config";
import { MainApiService } from "../services/mainApiService";
import {
  BriefcaseIcon,
  CheckCircleIcon,
  ClockIcon,
  InboxIcon,
  ListIcon,
  MapPinIcon,
  ShieldIcon,
  WrenchIcon,
} from "../components/Icons";
import { GridMap } from "../components/map/GridMap";
import { ComplaintGuidelinesPanel } from "../components/rag/ComplaintGuidelinesPanel";

/**
 * Staff / Employee Field Console.
 * - NO Staff Roster (relocated strictly to Administrator application & enforced at backend).
 * - Scoped strictly to this employee's own assigned complaints and assigned tasks.
 */
export function EmployeeDashboard({ user, activeTab = "assignments", onToast }) {
  const [complaints, setComplaints] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [outages, setOutages] = useState([]);
  const [mapData, setMapData] = useState(null);
  const [mapFilters, setMapFilters] = useState({ substation_id: "", feeder_id: "", transformer_id: "" });
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [focusedId, setFocusedId] = useState(null);
  const [expandedGuideId, setExpandedGuideId] = useState(null);
  const [gateMsg, setGateMsg] = useState("");

  const loadMapData = useCallback(async (nextFilters = mapFilters) => {
    try {
      setMapData(await MainApiService.getNetworkMap(nextFilters));
    } catch (err) {
      onToast?.(err.message || "Failed to load field GIS map.", "error");
    }
  }, [mapFilters, onToast]);

  const loadAll = useCallback(async () => {
    try {
      const [cmpList, taskList, outList] = await Promise.all([
        MainApiService.listComplaints({ limit: 200 }),
        MainApiService.listMyTasks(),
        MainApiService.listOutages(100),
      ]);
      setComplaints(Array.isArray(cmpList) ? cmpList : []);
      setTasks(Array.isArray(taskList) ? taskList : []);
      setOutages(Array.isArray(outList) ? outList : []);
    } catch (err) {
      onToast?.(err.message || "Failed to load your assignments.", "error");
    }
  }, [onToast]);

  useEffect(() => {
    loadAll();
    loadMapData({ substation_id: "", feeder_id: "", transformer_id: "" });
  }, []);

  const handleStatusChange = async (complaintId, newStatus) => {
    try {
      await MainApiService.updateComplaintStatus(complaintId, { status: newStatus });
      setComplaints((prev) =>
        prev.map((c) => (c.complaint_id === complaintId ? { ...c, status: newStatus } : c))
      );
      onToast?.(`${complaintId} updated to ${newStatus}.`, "success");
    } catch (err) {
      onToast?.(err.message || "Status update failed.", "error");
    }
  };

  const handleTaskStatus = async (taskId, nextStatus) => {
    try {
      await MainApiService.updateTaskStatus(taskId, nextStatus);
      setTasks((prev) =>
        prev.map((t) => (t.task_id === taskId ? { ...t, status: nextStatus } : t))
      );
      onToast?.(`Task ${taskId} marked ${nextStatus}.`, "success");
    } catch (err) {
      onToast?.(err.message || "Task update failed.", "error");
    }
  };

  const handleAttemptRestore = async (eventId) => {
    setGateMsg("");
    try {
      const res = await MainApiService.approveRestoration(eventId, {
        authorized_field_confirmation: false,
        rationale: "Staff verification check without matching approved field inspection.",
      });
      setGateMsg(`${eventId}: [${res.decision.toUpperCase()}] ${res.message}`);
      onToast?.(res.message, res.requires_review ? "error" : "success");
    } catch (err) {
      onToast?.(err.message, "error");
    }
  };

  const filtered = complaints.filter((c) => {
    const q = search.trim().toLowerCase();
    const matchQ =
      !q ||
      (c.complaint_id || "").toLowerCase().includes(q) ||
      (c.service_number || "").toLowerCase().includes(q) ||
      (c.complaint_text || "").toLowerCase().includes(q) ||
      (c.area || "").toLowerCase().includes(q) ||
      (c.feeder_id || "").toLowerCase().includes(q);
    const matchStatus = statusFilter === "ALL" || (c.status || "").toUpperCase() === statusFilter;
    return matchQ && matchStatus;
  });

  const openCount = complaints.filter((c) => c.status !== "RESOLVED").length;
  const resolvedCount = complaints.filter((c) => c.status === "RESOLVED").length;
  const activeTaskCount = tasks.filter((t) => t.status !== "COMPLETED").length;

  return (
    <div className="view-anim">
      <section className="hero-card">
        <div className="hero-top">
          <div>
            <h1>Field Console — {user.name}</h1>
            <p className="hero-sub">
              Manage your assigned complaints, personal task queue, and outage verification checks.
            </p>
          </div>
          <span
            className="role-chip"
            style={{ background: "rgba(255,255,255,0.14)", borderColor: "rgba(255,255,255,0.28)" }}
          >
            <BriefcaseIcon size={18} /> {user.employee_id || user.id} · {user.qualification_level || "Staff"}
          </span>
        </div>
        <div className="hero-meta-grid">
          <div className="meta-item"><span className="meta-label">Role</span><span className="meta-value">{user.role_title || "Field Staff"}</span></div>
          <div className="meta-item"><span className="meta-label">Substation</span><span className="meta-value">{user.substation_id || "—"}</span></div>
          <div className="meta-item"><span className="meta-label">Shift</span><span className="meta-value">{user.shift || "—"}</span></div>
          <div className="meta-item"><span className="meta-label">Availability</span><span className="meta-value">{user.availability_status || "AVAILABLE"}</span></div>
        </div>
      </section>

      <section className="stats-grid cols-4">
        <div className="stat-card">
          <div><div className="stat-label">My Complaints</div><div className="stat-value">{complaints.length}</div><div className="stat-hint">Assigned to you</div></div>
          <div className="stat-icon blue"><ListIcon /></div>
        </div>
        <div className="stat-card">
          <div><div className="stat-label">Open / Active</div><div className="stat-value">{openCount}</div><div className="stat-hint">In your queue</div></div>
          <div className="stat-icon amber"><ClockIcon /></div>
        </div>
        <div className="stat-card">
          <div><div className="stat-label">Active Tasks</div><div className="stat-value">{activeTaskCount}</div><div className="stat-hint">{tasks.length} total assigned</div></div>
          <div className="stat-icon sky"><WrenchIcon /></div>
        </div>
        <div className="stat-card">
          <div><div className="stat-label">Resolved</div><div className="stat-value">{resolvedCount}</div><div className="stat-hint">Completed complaints</div></div>
          <div className="stat-icon green"><CheckCircleIcon /></div>
        </div>
      </section>

      {activeTab === "assignments" && (
        <>
          <section className="panel">
            <div className="panel-header">
              <div className="panel-title-wrap">
                <div className="panel-icon"><WrenchIcon /></div>
                <div>
                  <h2>My Assigned Complaints</h2>
                  <p>
                    Click <strong>RAG Recommended Guidelines</strong> on any complaint to view inspection guidance, safety precautions, citations, and log observations. New complaints appear here once assigned by an Administrator.
                  </p>
                </div>
              </div>
              <div className="filters-bar">
                <input
                  className="control search-input"
                  placeholder="Search ID, service no., area..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
                <select className="control" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                  <option value="ALL">All Statuses</option>
                  {COMPLAINT_STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
                <button type="button" className="btn btn-secondary btn-sm" onClick={loadAll}>
                  Refresh
                </button>
              </div>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>ID</th><th>Service No.</th><th>Category / Lang</th><th>Complaint</th><th>Asset / Area</th><th>Status</th><th>Update</th></tr>
                </thead>
                <tbody>
                  {filtered.length > 0 ? (
                    filtered.map((c) => {
                      const isExpanded = expandedGuideId === c.complaint_id;
                      return (
                        <React.Fragment key={c.complaint_id}>
                          <tr className={isExpanded ? "vp-guide-row-open" : ""}>
                            <td className="id-cell">{c.complaint_id}</td>
                            <td>{c.service_number || "—"}</td>
                            <td><strong>{c.category}</strong><span className="sub-text">{c.language} · {c.priority}</span></td>
                            <td className="desc-cell">
                              {c.complaint_text}
                              <div style={{ marginTop: 8 }}>
                                <button
                                  type="button"
                                  className={`vp-guide-toggle${isExpanded ? " open" : ""}`}
                                  aria-expanded={isExpanded}
                                  onClick={() =>
                                    setExpandedGuideId((prev) =>
                                      prev === c.complaint_id ? null : c.complaint_id
                                    )
                                  }
                                >
                                  <span>{isExpanded ? "▾" : "▸"}</span>
                                  <span>RAG Recommended Guidelines</span>
                                </button>
                              </div>
                            </td>
                            <td style={{ whiteSpace: "nowrap" }}>
                              {c.feeder_id || "—"} / {c.transformer_id || "—"}
                              <span className="sub-text">{c.area || ""}</span>
                            </td>
                            <td><strong>{c.status}</strong></td>
                            <td>
                              <div className="actions-cell">
                                <select
                                  className="inline-select"
                                  value={c.status}
                                  onChange={(e) => handleStatusChange(c.complaint_id, e.target.value)}
                                >
                                  {COMPLAINT_STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
                                </select>
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() => setFocusedId(c.complaint_id)}
                                >
                                  <MapPinIcon size={14} /> Map
                                </button>
                              </div>
                            </td>
                          </tr>
                          {isExpanded && (
                            <tr className="vp-guide-expanded-row">
                              <td colSpan={7}>
                                <ComplaintGuidelinesPanel
                                  complaintId={c.complaint_id}
                                  onToast={onToast}
                                />
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                      );
                    })
                  ) : (
                    <tr>
                      <td colSpan={7}>
                        <div className="empty-state">
                          <InboxIcon />
                          <div>No assigned complaints match your filters. Once an Administrator assigns a complaint to you, it and its RAG Recommended Guidelines will appear here.</div>
                        </div>
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <GridMap
            title="My Field Assignments & Grid Map — Kurnool, AP"
            subtitle="Displays your assigned complaints alongside substations, risk-colored transformers, active outages, and simulated connections."
            substations={mapData?.substations || []}
            feeders={mapData?.feeders || []}
            transformers={mapData?.transformers || []}
            consumers={mapData?.consumers || []}
            outages={mapData?.outages || []}
            complaints={mapData?.complaints || []}
            topologyLinks={mapData?.topology_links || []}
            topologyDisclaimer={mapData?.topology_disclaimer}
            filterOptions={mapData?.options || null}
            filters={mapFilters}
            onFilterChange={(next) => {
              setMapFilters(next);
              setFocusedId(null);
              loadMapData(next);
            }}
            focusedId={focusedId}
            onSelectComplaint={(id) => setFocusedId(id)}
            height={440}
          />
        </>
      )}

      {activeTab === "tasks" && (
        <section className="panel">
          <div className="panel-header">
            <div className="panel-title-wrap">
              <div className="panel-icon"><WrenchIcon /></div>
              <div>
                <h2>My Assigned Tasks</h2>
                <p>Personal task queue assigned by the Administrator. You can only view and update your own tasks.</p>
              </div>
            </div>
            <span className="count-pill">{tasks.length} Tasks</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Task ID</th><th>Issue</th><th>Asset</th><th>Substation</th><th>Priority</th><th>Status</th><th>Update</th></tr>
              </thead>
              <tbody>
                {tasks.length > 0 ? (
                  tasks.map((t) => (
                    <tr key={t.task_id}>
                      <td className="id-cell">{t.task_id}</td>
                      <td className="desc-cell">{t.issue}</td>
                      <td>{t.asset_id || "—"}</td>
                      <td>{t.substation_id || "—"}</td>
                      <td><strong>{t.priority}</strong></td>
                      <td><strong>{t.status}</strong></td>
                      <td>
                        <select
                          className="inline-select"
                          value={t.status}
                          onChange={(e) => handleTaskStatus(t.task_id, e.target.value)}
                        >
                          <option value="OPEN">OPEN</option>
                          <option value="IN_PROGRESS">IN_PROGRESS</option>
                          <option value="COMPLETED">COMPLETED</option>
                        </select>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={7}>
                      <div className="empty-state">
                        <InboxIcon />
                        <div>No field tasks currently assigned to {user.employee_id || user.id}.</div>
                      </div>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {activeTab === "outages" && (
        <section className="panel">
          <div className="panel-header">
            <div className="panel-title-wrap">
              <div className="panel-icon"><ShieldIcon /></div>
              <div>
                <h2>Outage Evidence &amp; Restoration Gate</h2>
                <p>Supply restoration cannot be confirmed without a matching authorized and approved field inspection.</p>
              </div>
            </div>
          </div>
          <div className="panel-body">
            {gateMsg && <div className="banner error visible">{gateMsg}</div>}
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Event ID</th><th>Type</th><th>Asset</th><th>Affected</th><th>Restoration Status</th><th>Field Note</th><th>Verification</th></tr>
              </thead>
              <tbody>
                {outages.map((o) => (
                  <tr key={o.event_id}>
                    <td className="id-cell">{o.event_id}</td>
                    <td>{o.event_type}</td>
                    <td>{o.feeder_id || "—"} / {o.transformer_id || "—"}<span className="sub-text">{o.area || ""}</span></td>
                    <td>{o.affected_consumer_count ?? "—"}</td>
                    <td><strong>{o.restoration_status}</strong><span className="sub-text">{o.verification_state || ""}</span></td>
                    <td className="desc-cell">{o.field_note || "—"}</td>
                    <td>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => handleAttemptRestore(o.event_id)}>
                        Verify Restoration
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
