import React, { useCallback, useEffect, useState } from "react";
import { RAG_UPLOAD_CATEGORIES } from "../constants/config";
import { MainApiService } from "../services/mainApiService";
import { ForecastChart } from "../components/charts/ForecastChart";
import { GridMap } from "../components/map/GridMap";
import { KnowledgeAnswerCard } from "../components/rag/KnowledgeAnswerCard";
import { ComplaintGuidelinesPanel } from "../components/rag/ComplaintGuidelinesPanel";
import {
  ActivityIcon,
  AlertCircleIcon,
  BoltIcon,
  BriefcaseIcon,
  CheckCircleIcon,
  ListIcon,
  ShieldIcon,
  UsersIcon,
} from "../components/Icons";

function riskColor(level = "") {
  const l = String(level).toUpperCase();
  if (l === "HIGH" || l === "CRITICAL") return { bg: "#fee2e2", color: "#b91c1c" };
  if (l === "MEDIUM") return { bg: "#fef3c7", color: "#92400e" };
  if (l === "LOW" || l === "NORMAL" || l === "AVAILABLE" || l === "COMPLETED") {
    return { bg: "#dcfce7", color: "#166534" };
  }
  return { bg: "#e0f2fe", color: "#075985" };
}

export function AdminDashboard({
  user,
  activeTab = "forecast",
  onChangeTab,
  onToast,
}) {
  const [dashboard, setDashboard] = useState(null);
  const [mapData, setMapData] = useState(null);
  const [mapFilters, setMapFilters] = useState({ substation_id: "", feeder_id: "", transformer_id: "" });
  const [feeders, setFeeders] = useState([]);
  const [transformers, setTransformers] = useState([]);
  const [complaints, setComplaints] = useState([]);
  const [outages, setOutages] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [maintenance, setMaintenance] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [consumers, setConsumers] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [pendingApprovals, setPendingApprovals] = useState([]);
  const [focusedMapId, setFocusedMapId] = useState(null);
  const [expandedAdminGuideId, setExpandedAdminGuideId] = useState(null);

  // Staff Roster filters & Assign Task form
  const [rosterSubstation, setRosterSubstation] = useState("");
  const [rosterAvailability, setRosterAvailability] = useState("ALL");
  const [taskEmployeeId, setTaskEmployeeId] = useState("EMP-001");
  const [taskAssetId, setTaskAssetId] = useState("KUR-F01");
  const [taskPriority, setTaskPriority] = useState("MEDIUM");
  const [taskIssue, setTaskIssue] = useState("");
  const [taskBusy, setTaskBusy] = useState(false);

  // Forecasting controls
  const [selectedFeeder, setSelectedFeeder] = useState("KUR-F01");
  const [horizonHours, setHorizonHours] = useState(24);
  const [tempDelta, setTempDelta] = useState(0);
  const [feederFc, setFeederFc] = useState(null);
  const [feederHist, setFeederHist] = useState([]);
  const [mitigation, setMitigation] = useState(null);
  const [selectedTx, setSelectedTx] = useState("KUR-DT-01");
  const [txFc, setTxFc] = useState(null);
  const [fcLoading, setFcLoading] = useState(false);

  // RAG document ingestion & Q&A
  const [ragDocs, setRagDocs] = useState({ total_documents: 0, total_chunks: 0, documents: [] });
  const [uploadFile, setUploadFile] = useState(null);
  const [uploadCategory, setUploadCategory] = useState("guidelines");
  const [uploadTier, setUploadTier] = useState("demo");
  const [uploadVersion, setUploadVersion] = useState("1.0");
  const [uploading, setUploading] = useState(false);
  const [ragQuery, setRagQuery] = useState("What maintenance guidance is available for transformers?");
  const [ragAskedQuestion, setRagAskedQuestion] = useState("");
  const [ragSearchResult, setRagSearchResult] = useState(null);
  const [ragAsking, setRagAsking] = useState(false);

  // AI Agents outputs
  const [clusterResult, setClusterResult] = useState(null);
  const [coordResult, setCoordResult] = useState(null);
  const [meterHealthResult, setMeterHealthResult] = useState(null);
  const [f12Result, setF12Result] = useState(null);
  const [evalResult, setEvalResult] = useState(null);
  const [aiBusy, setAiBusy] = useState(false);

  const loadMapData = useCallback(async (nextFilters = mapFilters) => {
    try {
      setMapData(await MainApiService.getNetworkMap(nextFilters));
    } catch (err) {
      onToast?.(err.message || "Failed to load GIS map data.", "error");
    }
  }, [mapFilters, onToast]);

  const loadStaffAndTasks = useCallback(async () => {
    try {
      const [emp, tk] = await Promise.all([
        MainApiService.listEmployees(),
        MainApiService.listTasks(),
      ]);
      setEmployees(Array.isArray(emp) ? emp : []);
      setTasks(Array.isArray(tk) ? tk : []);
    } catch (err) {
      onToast?.(err.message || "Failed to load staff roster.", "error");
    }
  }, [onToast]);

  const loadCore = useCallback(async () => {
    try {
      const [dash, fd, tx, cmp, out, al, mn, cons, logs] = await Promise.all([
        MainApiService.getDashboard(),
        MainApiService.getFeeders(),
        MainApiService.getTransformers(),
        MainApiService.listComplaints({ limit: 150 }),
        MainApiService.listOutages(100),
        MainApiService.listAlerts(100),
        MainApiService.listMaintenance(),
        MainApiService.listConsumersMasked("", 60),
        MainApiService.listAuditLogs(40),
      ]);
      setDashboard(dash);
      setFeeders(fd);
      setTransformers(tx);
      setComplaints(cmp);
      setOutages(out);
      setAlerts(al);
      setMaintenance(mn);
      setConsumers(cons);
      setAuditLogs(logs);
    } catch (err) {
      onToast?.(err.message || "Failed to load admin overview.", "error");
    }
  }, [onToast]);

  const loadRagDocs = useCallback(async () => {
    try {
      setRagDocs(await MainApiService.listRagDocuments());
    } catch {
      setRagDocs({ total_documents: 0, total_chunks: 0, documents: [] });
    }
  }, []);

  const loadApprovals = useCallback(async () => {
    try {
      setPendingApprovals(await MainApiService.listPendingApprovals());
    } catch {
      setPendingApprovals([]);
    }
  }, []);

  const runFeederForecast = useCallback(async (fid = selectedFeeder, h = horizonHours, td = tempDelta) => {
    setFcLoading(true);
    try {
      const [fc, hist, mit] = await Promise.all([
        MainApiService.forecastFeeder({ feeder_id: fid, horizon_hours: h, temperature_delta_c: td }),
        MainApiService.getAssetTelemetry(fid, Math.min(Math.max(h, 48), 168)),
        MainApiService.overloadMitigation({ feeder_id: fid, horizon_hours: h, temperature_delta_c: td }),
      ]);
      setFeederFc(fc);
      setFeederHist(hist);
      setMitigation(mit);
    } catch (err) {
      onToast?.(err.message || "Forecast service error.", "error");
    } finally {
      setFcLoading(false);
    }
  }, [selectedFeeder, horizonHours, tempDelta, onToast]);

  const runTxForecast = useCallback(async (tid = selectedTx) => {
    try {
      const fc = await MainApiService.forecastTransformer({
        transformer_id: tid,
        horizon_days: 7,
        temperature_delta_c: tempDelta,
      });
      setTxFc(fc);
    } catch (err) {
      onToast?.(err.message || "Transformer forecast error.", "error");
    }
  }, [selectedTx, tempDelta, onToast]);

  useEffect(() => {
    loadCore();
    loadStaffAndTasks();
    loadMapData({ substation_id: "", feeder_id: "", transformer_id: "" });
    loadRagDocs();
    loadApprovals();
    runFeederForecast("KUR-F01", 24, 0);
    runTxForecast("KUR-DT-01");
  }, []);

  const handleCreateTask = async (e) => {
    e.preventDefault();
    if (taskIssue.trim().length < 5) {
      onToast?.("Please enter a task description (at least 5 characters).", "error");
      return;
    }
    const targetEmp = employees.find((emp) => emp.employee_id === taskEmployeeId);
    setTaskBusy(true);
    try {
      const created = await MainApiService.createTask({
        assigned_employee_id: taskEmployeeId,
        substation_id: targetEmp?.substation_id || undefined,
        asset_id: taskAssetId || undefined,
        priority: taskPriority,
        issue: taskIssue.trim(),
      });
      setTaskIssue("");
      onToast?.(`Task ${created.task_id} assigned to ${taskEmployeeId}.`, "success");
      await loadStaffAndTasks();
    } catch (err) {
      onToast?.(err.message || "Could not assign task.", "error");
    } finally {
      setTaskBusy(false);
    }
  };

  const handleUploadDoc = async (e) => {
    e.preventDefault();
    if (!uploadFile) {
      onToast?.("Please select a PDF, DOCX, TXT, or MD file to ingest.", "error");
      return;
    }
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", uploadFile);
      fd.append("category", uploadCategory);
      fd.append("tier", uploadTier);
      fd.append("version", uploadVersion);
      fd.append("verification_status", uploadTier === "approved" ? "approved" : "synthetic_demo");
      const res = await MainApiService.uploadRagDocument(fd);
      onToast?.(`Document '${uploadFile.name}' ingested (${res.document?.chunk_count ?? 0} chunks).`, "success");
      setUploadFile(null);
      await loadRagDocs();
      await loadCore();
    } catch (err) {
      onToast?.(err.message || "Document ingestion failed.", "error");
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteDoc = async (docId) => {
    try {
      await MainApiService.deleteRagDocument(docId);
      onToast?.("Document removed from knowledge store.", "success");
      await loadRagDocs();
    } catch (err) {
      onToast?.(err.message || "Delete failed.", "error");
    }
  };

  const handleRagSearch = async (e) => {
    e.preventDefault();
    const q = ragQuery.trim();
    if (q.length < 3) {
      onToast?.("Please enter at least 3 characters.", "error");
      return;
    }
    setRagAsking(true);
    setRagAskedQuestion(q);
    try {
      const res = await MainApiService.askRagKnowledge({ question: q, top_k: 5 });
      setRagSearchResult(res);
    } catch {
      setRagSearchResult({
        answer_markdown:
          "The knowledge service could not be reached right now. Please try again shortly or consult an authorized engineer.",
        answer_mode: "unavailable",
        evidence_available: false,
        notices: ["No answer was generated because the knowledge service is unavailable."],
        sources: [],
      });
    } finally {
      setRagAsking(false);
    }
  };

  const runAction = async (fn, setter, label) => {
    setAiBusy(true);
    try {
      const res = await fn();
      setter(res);
      onToast?.(`${label} completed.`, "success");
    } catch (err) {
      onToast?.(err.message || `${label} failed.`, "error");
    } finally {
      setAiBusy(false);
    }
  };

  const counts = dashboard?.counts || {};
  const fcPoints =
    feederFc?.hourly_points || feederFc?.points || feederFc?.hourly_forecast || [];
  const txPoints =
    txFc?.daily_points || txFc?.points || txFc?.daily_forecast || [];
  const rc = riskColor(feederFc?.risk_level);

  // Staff Roster computed summaries & filters
  const filteredEmployees = employees.filter((e) => {
    const matchSs = !rosterSubstation || e.substation_id === rosterSubstation;
    const matchAv =
      rosterAvailability === "ALL" ||
      String(e.availability_status || "").toUpperCase() === rosterAvailability;
    return matchSs && matchAv;
  });
  const totalAvailable = employees.filter((e) => String(e.availability_status).toUpperCase() === "AVAILABLE").length;
  const totalActiveTasks = tasks.filter((t) => t.status !== "COMPLETED").length;
  const totalCompletedTasks = tasks.filter((t) => t.status === "COMPLETED").length;
  const substationIds = Array.from(new Set(employees.map((e) => e.substation_id).filter(Boolean))).sort();

  return (
    <div className="view-anim">
      <section className="hero-card">
        <div className="hero-top">
          <div>
            <h1>Command Center — {user.name}</h1>
            <p className="hero-sub">
              Real-time grid forecasting, clustered GIS topology, staff workload management, and evidence-grounded AI decision support.
            </p>
          </div>
          <span
            className="role-chip"
            style={{ background: "rgba(255,255,255,0.14)", borderColor: "rgba(255,255,255,0.28)" }}
          >
            <ShieldIcon size={17} />
            <span className={`vp-service-dot${dashboard?.database_connected ? "" : " offline"}`} />
            DB {dashboard?.database_connected ? "Connected" : "Offline"}
          </span>
        </div>
      </section>

      <section className="stats-grid cols-5">
        <div className="stat-card"><div><div className="stat-label">Feeders / DTs</div><div className="stat-value">{counts.feeders ?? 0} / {counts.transformers ?? 0}</div><div className="stat-hint">{counts.substations ?? 0} substations</div></div><div className="stat-icon indigo"><BoltIcon /></div></div>
        <div className="stat-card"><div><div className="stat-label">Consumers</div><div className="stat-value">{counts.consumers ?? 0}</div><div className="stat-hint">Masked in shared views</div></div><div className="stat-icon blue"><UsersIcon /></div></div>
        <div className="stat-card"><div><div className="stat-label">Telemetry Rows</div><div className="stat-value">{((counts.feeder_hourly_readings ?? 0) + (counts.transformer_daily_readings ?? 0)).toLocaleString()}</div><div className="stat-hint">365-day dataset</div></div><div className="stat-icon sky"><ActivityIcon /></div></div>
        <div className="stat-card"><div><div className="stat-label">Open Complaints</div><div className="stat-value">{counts.open_complaints ?? 0}</div><div className="stat-hint">of {counts.complaints ?? 0} total</div></div><div className="stat-icon amber"><AlertCircleIcon /></div></div>
        <div className="stat-card"><div><div className="stat-label">Staff Available</div><div className="stat-value">{totalAvailable} / {employees.length}</div><div className="stat-hint">{totalActiveTasks} active tasks</div></div><div className="stat-icon green"><CheckCircleIcon /></div></div>
      </section>

      {/* DEMAND FORECASTING & GRAPHS */}
      {activeTab === "forecast" && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2>Demand Forecasting &amp; Overload Risk</h2>
              <p>Synthetic demo bands: LOW &lt;70%, MEDIUM 70–&lt;90%, HIGH ≥90% (not official utility limits).</p>
            </div>
            <div className="filters-bar">
              <select
                className="control"
                value={selectedFeeder}
                onChange={(e) => {
                  setSelectedFeeder(e.target.value);
                  runFeederForecast(e.target.value, horizonHours, tempDelta);
                }}
              >
                {feeders.map((f) => <option key={f.asset_id} value={f.asset_id}>{f.asset_id} — {f.name}</option>)}
              </select>
              <select
                className="control"
                value={horizonHours}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setHorizonHours(v);
                  runFeederForecast(selectedFeeder, v, tempDelta);
                }}
              >
                <option value={24}>24 Hours</option>
                <option value={168}>7 Days (168h)</option>
                <option value={720}>30 Days (720h)</option>
              </select>
              <label style={{ fontSize: "0.78rem", display: "inline-flex", alignItems: "center", gap: 6, color: "#334155" }}>
                Heatwave Δ°C: <strong>{tempDelta >= 0 ? `+${tempDelta}` : tempDelta}</strong>
                <input type="range" min={-5} max={10} step={1} value={tempDelta} onChange={(e) => setTempDelta(Number(e.target.value))} />
              </label>
              <button type="button" className="btn btn-primary btn-sm" disabled={fcLoading} onClick={() => runFeederForecast(selectedFeeder, horizonHours, tempDelta)}>
                {fcLoading ? "Running..." : "Run Forecast"}
              </button>
            </div>
          </div>

          <div className="panel-body" style={{ display: "grid", gap: 16 }}>
            {feederFc && (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 12 }}>
                <div className="detail-box"><div className="detail-label">Rated Capacity</div><div className="detail-val">{feederFc.rated_capacity_kva} kVA</div></div>
                <div className="detail-box"><div className="detail-label">Current Load</div><div className="detail-val">{feederFc.current_load_kva} kVA</div></div>
                <div className="detail-box"><div className="detail-label">Predicted Peak</div><div className="detail-val">{feederFc.peak_load_kva} kVA</div></div>
                <div className="detail-box"><div className="detail-label">Peak Utilisation</div><div className="detail-val">{feederFc.peak_utilisation_pct ?? feederFc.utilisation_pct ?? "—"}%</div></div>
                <div className="detail-box">
                  <div className="detail-label">Risk Level</div>
                  <div className="detail-val">
                    <span className="status-badge" style={{ background: rc.bg, color: rc.color }}>{feederFc.risk_level}</span>
                  </div>
                </div>
              </div>
            )}

            <ForecastChart
              title={`Feeder ${selectedFeeder} — ${horizonHours}h Predicted Demand`}
              subtitle="HistGradientBoostingRegressor with P10–P90 uncertainty interval"
              points={fcPoints}
              ratedCapacityKva={feederFc?.rated_capacity_kva}
              mode="forecast"
            />

            <ForecastChart
              title={`Feeder ${selectedFeeder} — Observed Historical Load`}
              subtitle="Recent hourly readings stored in PostgreSQL"
              points={feederHist}
              ratedCapacityKva={feederFc?.rated_capacity_kva}
              mode="history"
            />

            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 16 }}>
              <div style={{ background: "#f0fdfa", border: "1px solid #ccfbf1", borderRadius: 12, padding: 14 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                  <strong>Transformer 7-Day Peak Forecast</strong>
                  <select className="inline-select" value={selectedTx} onChange={(e) => { setSelectedTx(e.target.value); runTxForecast(e.target.value); }}>
                    {transformers.map((t) => <option key={t.asset_id} value={t.asset_id}>{t.asset_id} ({t.rated_capacity_kva} kVA)</option>)}
                  </select>
                </div>
                <ForecastChart
                  title={`${selectedTx} — 7-Day Peak kVA`}
                  points={txPoints}
                  ratedCapacityKva={txFc?.rated_capacity_kva}
                  mode="forecast"
                  height={210}
                />
              </div>

              <div style={{ background: "#f8fafc", border: "1px solid #d9eae7", borderRadius: 12, padding: 14 }}>
                <strong>Overload Mitigation Advisory (Switching Blocked)</strong>
                {mitigation ? (
                  <div style={{ marginTop: 8, fontSize: "0.84rem", color: "#334155" }}>
                    <div>
                      Timing: <strong>{mitigation.overload_timing}</strong> · Shortfall: <strong>{mitigation.capacity_shortfall_kva} kVA</strong> · Physical switching blocked: <strong>{String(mitigation.physical_actions_blocked)}</strong>
                    </div>
                    <ul style={{ margin: "8px 0 0 18px", display: "grid", gap: 4 }}>
                      {(mitigation.recommended_mitigation_options || []).slice(0, 6).map((opt, idx) => (
                        <li key={idx}>
                          <strong>{opt.label || opt.strategy || opt.option_name}</strong>{" "}
                          {opt.projected_utilisation_pct !== undefined && `→ ${opt.projected_utilisation_pct}%`}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : (
                  <p style={{ color: "#64748b", fontSize: "0.84rem" }}>Run a feeder forecast to generate mitigation options.</p>
                )}
              </div>
            </div>
          </div>
        </section>
      )}

      {/* LIVE GRID GIS MAP */}
      {activeTab === "map" && (
        <GridMap
          title="Kurnool Distribution Network — Live GIS Map"
          subtitle="4 substations, 12 feeders, 16 risk-colored transformers, 400 clustered consumer meters (masked), active outages, and simulated SS→DT connections."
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
            setFocusedMapId(null);
            loadMapData(next);
          }}
          focusedId={focusedMapId}
          onSelectComplaint={(id) => setFocusedMapId(id)}
          onSelectTransformer={(dtId) => {
            setSelectedTx(dtId);
            runTxForecast(dtId);
            onChangeTab?.("forecast");
          }}
          height={540}
        />
      )}

      {/* ADMIN-ONLY STAFF ROSTER & TASK ASSIGNMENT */}
      {activeTab === "staff" && (
        <div className="tables-stack">
          <section className="stats-grid cols-4">
            <div className="stat-card"><div><div className="stat-label">Total Staff</div><div className="stat-value">{employees.length}</div><div className="stat-hint">Across {substationIds.length} substations</div></div><div className="stat-icon indigo"><UsersIcon /></div></div>
            <div className="stat-card"><div><div className="stat-label">Available Now</div><div className="stat-value">{totalAvailable}</div><div className="stat-hint">Ready for assignment</div></div><div className="stat-icon green"><CheckCircleIcon /></div></div>
            <div className="stat-card"><div><div className="stat-label">Active Tasks</div><div className="stat-value">{totalActiveTasks}</div><div className="stat-hint">Open or in progress</div></div><div className="stat-icon blue"><BriefcaseIcon /></div></div>
            <div className="stat-card"><div><div className="stat-label">Completed Tasks</div><div className="stat-value">{totalCompletedTasks}</div><div className="stat-hint">Verified closed</div></div><div className="stat-icon amber"><CheckCircleIcon /></div></div>
          </section>

          <section className="panel">
            <div className="panel-header">
              <div>
                <h2>Assign Field Task (Human-Approved)</h2>
                <p>No automatic crew dispatch — administrators explicitly assign tasks to eligible staff.</p>
              </div>
            </div>
            <div className="panel-body">
              <form onSubmit={handleCreateTask}>
                <div className="form-grid-2">
                  <div className="form-group">
                    <label>Assign To Staff *</label>
                    <select className="control" value={taskEmployeeId} onChange={(e) => setTaskEmployeeId(e.target.value)}>
                      {employees.map((e) => (
                        <option key={e.employee_id} value={e.employee_id}>
                          {e.employee_id} — {e.name} ({e.qualification_level}, {e.substation_id}, {e.availability_status})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="form-group">
                    <label>Asset ID (Feeder / DT)</label>
                    <input className="control" value={taskAssetId} onChange={(e) => setTaskAssetId(e.target.value)} placeholder="e.g. KUR-DT-01 or KUR-F01" />
                  </div>
                  <div className="form-group">
                    <label>Priority</label>
                    <select className="control" value={taskPriority} onChange={(e) => setTaskPriority(e.target.value)}>
                      <option value="LOW">LOW</option>
                      <option value="MEDIUM">MEDIUM</option>
                      <option value="HIGH">HIGH</option>
                    </select>
                  </div>
                  <div className="form-group">
                    <label>Task Instructions *</label>
                    <input className="control" value={taskIssue} onChange={(e) => setTaskIssue(e.target.value)} placeholder="Inspect transformer oil level and phase balance" />
                  </div>
                </div>
                <div className="form-actions">
                  <button type="submit" className="btn btn-primary" disabled={taskBusy}>
                    {taskBusy ? "Assigning..." : "Assign Task"}
                  </button>
                </div>
              </form>
            </div>
          </section>

          <section className="panel">
            <div className="panel-header">
              <div>
                <h2>Complete Staff Roster &amp; Workload</h2>
                <p>Administrator-only view of staff availability, substation allocation, workload, and completed tasks.</p>
              </div>
              <div className="filters-bar">
                <select className="control" value={rosterSubstation} onChange={(e) => setRosterSubstation(e.target.value)}>
                  <option value="">All Substations</option>
                  {substationIds.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
                <select className="control" value={rosterAvailability} onChange={(e) => setRosterAvailability(e.target.value)}>
                  <option value="ALL">All Availability</option>
                  <option value="AVAILABLE">Available</option>
                  <option value="UNAVAILABLE">Unavailable</option>
                </select>
                <button type="button" className="btn btn-secondary btn-sm" onClick={loadStaffAndTasks}>Refresh</button>
              </div>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Name</th>
                    <th>Role / Level</th>
                    <th>Substation</th>
                    <th>Shift</th>
                    <th>Availability</th>
                    <th>Assigned Complaints</th>
                    <th>Tasks (Active / Done)</th>
                    <th>Workload</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredEmployees.map((e) => {
                    const avStyle = riskColor(e.availability_status);
                    const wlStyle = riskColor(e.workload_level);
                    return (
                      <tr key={e.employee_id}>
                        <td className="id-cell">{e.employee_id}</td>
                        <td><strong>{e.name}</strong><span className="sub-text">{e.masked_contact}</span></td>
                        <td>{e.role}<span className="sub-text">{e.qualification_level}</span></td>
                        <td>{e.substation_id}<span className="sub-text">{e.substation_area}</span></td>
                        <td>{e.shift || "—"}</td>
                        <td><span className="status-badge" style={{ background: avStyle.bg, color: avStyle.color }}>{e.availability_status}</span></td>
                        <td>{e.assigned_complaints} <span className="sub-text">{e.active_complaints} active · {e.resolved_complaints} resolved</span></td>
                        <td>{e.active_tasks} / {e.completed_tasks}</td>
                        <td><span className="status-badge" style={{ background: wlStyle.bg, color: wlStyle.color }}>{e.workload_level} ({e.active_workload})</span></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel">
            <div className="panel-header"><h2>All Assigned Field Tasks ({tasks.length})</h2></div>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Task ID</th><th>Assigned To</th><th>Asset</th><th>Substation</th><th>Issue</th><th>Priority</th><th>Status</th></tr></thead>
                <tbody>
                  {tasks.length > 0 ? tasks.map((t) => (
                    <tr key={t.task_id}>
                      <td className="id-cell">{t.task_id}</td>
                      <td>{t.assigned_employee_id || "—"}</td>
                      <td>{t.asset_id || "—"}</td>
                      <td>{t.substation_id || "—"}</td>
                      <td className="desc-cell">{t.issue}</td>
                      <td><strong>{t.priority}</strong></td>
                      <td><strong>{t.status}</strong></td>
                    </tr>
                  )) : (
                    <tr><td colSpan={7} style={{ textAlign: "center", padding: 18, color: "#64748b" }}>No field tasks created yet. Use the form above to assign one.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {/* KNOWLEDGE ASSISTANT & DOCUMENT INGESTION */}
      {activeTab === "rag" && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2>Knowledge Assistant &amp; Document Management</h2>
              <p>Ask operational questions grounded strictly in uploaded guidance documents, or ingest PDF, DOCX, TXT, or Markdown guidelines across all utility categories.</p>
            </div>
            <span className="count-pill">{ragDocs.total_documents} Active Docs</span>
          </div>

          <div className="panel-body" style={{ display: "grid", gap: 20 }}>
            <form onSubmit={handleRagSearch} style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <input
                className="control"
                style={{ flex: 1, minWidth: 260 }}
                value={ragQuery}
                onChange={(e) => setRagQuery(e.target.value)}
                placeholder="Ask a question in English, Telugu, or Romanized Telugu..."
              />
              <button type="submit" className="btn btn-primary" disabled={ragAsking}>
                {ragAsking ? "Finding Guidance..." : "Ask Knowledge Assistant"}
              </button>
            </form>

            {ragSearchResult && (
              <KnowledgeAnswerCard result={ragSearchResult} question={ragAskedQuestion} />
            )}

            <form onSubmit={handleUploadDoc} style={{ background: "#f0fdfa", border: "1px solid #99f6e4", borderRadius: 12, padding: 16 }}>
              <div className="form-grid-2">
                <div className="form-group">
                  <label>Document File (PDF, DOCX, TXT, MD) *</label>
                  <input type="file" accept=".pdf,.docx,.txt,.md" className="control" onChange={(e) => setUploadFile(e.target.files?.[0] || null)} />
                </div>
                <div className="form-group">
                  <label>Category *</label>
                  <select className="control" value={uploadCategory} onChange={(e) => setUploadCategory(e.target.value)}>
                    {RAG_UPLOAD_CATEGORIES.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
                  </select>
                </div>
                <div className="form-group">
                  <label>Approval Tier</label>
                  <select className="control" value={uploadTier} onChange={(e) => setUploadTier(e.target.value)}>
                    <option value="demo">Demo / Draft</option>
                    <option value="approved">Approved (engineer-verified)</option>
                  </select>
                </div>
                <div className="form-group">
                  <label>Version</label>
                  <input className="control" value={uploadVersion} onChange={(e) => setUploadVersion(e.target.value)} />
                </div>
              </div>
              <div className="form-actions">
                <button type="submit" className="btn btn-primary" disabled={uploading}>
                  {uploading ? "Ingesting Document..." : "Ingest Document"}
                </button>
              </div>
            </form>

            <div className="table-wrap">
              <table>
                <thead><tr><th>Document Name</th><th>Category</th><th>Status</th><th>Pages</th><th>Action</th></tr></thead>
                <tbody>
                  {(ragDocs.documents || []).map((doc) => (
                    <tr key={doc.document_id}>
                      <td><strong>{doc.document_name}</strong></td>
                      <td>{doc.category}</td>
                      <td>{doc.verification_status} · {doc.draft_status}</td>
                      <td>{doc.page_count}</td>
                      <td><button type="button" className="btn btn-secondary btn-sm" onClick={() => handleDeleteDoc(doc.document_id)}>Delete</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      {/* COMPLAINTS & CLUSTERING */}
      {activeTab === "complaints" && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2>All Complaints &amp; Multilingual Clustering</h2>
              <p>Similarity alone never merges distinct village or asset incidents.</p>
            </div>
            <button type="button" className="btn btn-primary btn-sm" disabled={aiBusy} onClick={() => runAction(() => MainApiService.clusterComplaints(), setClusterResult, "Multilingual clustering")}>
              Run Complaint Clustering
            </button>
          </div>
          {clusterResult && (
            <div className="panel-body">
              <div className="banner success visible" style={{ display: "block" }}>
                <strong>Clustering Complete:</strong> Analyzed {clusterResult.total_complaints_analyzed} complaints → {clusterResult.candidate_group_count} candidate group(s), {clusterResult.prevented_false_merges} false merge(s) prevented.
              </div>
            </div>
          )}
          <div className="table-wrap">
            <table>
              <thead><tr><th>ID</th><th>Service No.</th><th>Assign Staff</th><th>Language</th><th>Complaint</th><th>Asset</th><th>Status</th></tr></thead>
              <tbody>
                {complaints.slice(0, 80).map((c) => {
                  const isOpen = expandedAdminGuideId === c.complaint_id;
                  return (
                    <React.Fragment key={c.complaint_id}>
                      <tr className={isOpen ? "vp-guide-row-open" : ""}>
                        <td className="id-cell">{c.complaint_id}</td>
                        <td>{c.service_number || "—"}</td>
                        <td>
                          <select
                            className="inline-select"
                            aria-label={`Assign staff for ${c.complaint_id}`}
                            value={c.assigned_employee_id || ""}
                            onChange={async (e) => {
                              const nextEmp = e.target.value;
                              try {
                                await MainApiService.updateComplaintStatus(c.complaint_id, {
                                  status: c.status,
                                  assigned_employee_id: nextEmp,
                                });
                                setComplaints((prev) =>
                                  prev.map((row) =>
                                    row.complaint_id === c.complaint_id
                                      ? { ...row, assigned_employee_id: nextEmp || null }
                                      : row
                                  )
                                );
                                loadStaffAndTasks();
                                onToast?.(
                                  nextEmp
                                    ? `${c.complaint_id} assigned to ${nextEmp}.`
                                    : `${c.complaint_id} unassigned.`,
                                  "success"
                                );
                              } catch (err) {
                                onToast?.(err.message || "Assignment failed.", "error");
                              }
                            }}
                          >
                            <option value="">Unassigned</option>
                            {employees.map((emp) => (
                              <option key={emp.employee_id} value={emp.employee_id}>
                                {emp.employee_id} ({emp.substation_id})
                              </option>
                            ))}
                          </select>
                        </td>
                        <td>{c.language}</td>
                        <td className="desc-cell">
                          {c.complaint_text}
                          <div style={{ marginTop: 8 }}>
                            <button
                              type="button"
                              className={`vp-guide-toggle${isOpen ? " open" : ""}`}
                              aria-expanded={isOpen}
                              onClick={() =>
                                setExpandedAdminGuideId((prev) =>
                                  prev === c.complaint_id ? null : c.complaint_id
                                )
                              }
                            >
                              <span>{isOpen ? "▾" : "▸"}</span>
                              <span>RAG Recommended Guidelines</span>
                            </button>
                          </div>
                        </td>
                        <td>{c.feeder_id || "—"} / {c.transformer_id || "—"}</td>
                        <td><strong>{c.status}</strong><span className="sub-text">{c.priority}</span></td>
                      </tr>
                      {isOpen && (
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
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* AI AGENTS, METER HEALTH, F-12 & APPROVALS */}
      {activeTab === "agents" && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2>Multi-Agent Coordination, Meter Health &amp; Evaluations</h2>
              <p>Automated dispatch, switching, and theft accusations remain strictly blocked by policy.</p>
            </div>
            <div className="filters-bar">
              <button type="button" className="btn btn-primary btn-sm" disabled={aiBusy} onClick={() => runAction(() => MainApiService.coordinatePS03({ feeder_id: selectedFeeder, horizon_hours: 24 }), setCoordResult, "PS-03 Coordinator")}>Run Coordinator ({selectedFeeder})</button>
              <button type="button" className="btn btn-secondary btn-sm" disabled={aiBusy} onClick={() => runAction(() => MainApiService.runMeterHealth({}), setMeterHealthResult, "Meter Health")}>Meter Health</button>
              <button type="button" className="btn btn-secondary btn-sm" disabled={aiBusy} onClick={() => runAction(() => MainApiService.analyzeF12(), setF12Result, "F-12 Scenario")}>Analyze F-12</button>
              <button type="button" className="btn btn-secondary btn-sm" disabled={aiBusy} onClick={() => runAction(() => MainApiService.runEvaluations(), setEvalResult, "25 PS-03 Evals")}>Run 25 Evals</button>
            </div>
          </div>
          <div className="panel-body" style={{ display: "grid", gap: 16 }}>
            {coordResult && (
              <div className="detail-box">
                <strong>Coordinator ({selectedFeeder})</strong> — Risk: <strong>{coordResult.risk_level}</strong> · Auto actions taken: <strong>{coordResult.auto_actions_taken}</strong> · References attached: <strong>{(coordResult.rag_citations || []).length}</strong>
              </div>
            )}
            {meterHealthResult && (
              <div className="detail-box">
                <strong>Smart Meter Diagnostics ({meterHealthResult.analyzed_meter_count} meters):</strong>{" "}
                {Object.entries(meterHealthResult.category_counts || {}).map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join(" · ")}
              </div>
            )}
            {f12Result && (
              <div className="detail-box">
                <strong>Held-Out Scenario F-12:</strong> Risk <strong>{f12Result.risk_level}</strong> · Complaints: <strong>{f12Result.complaints_count}</strong> · Restoration confirmed: <strong>{String(f12Result.restoration_confirmed)}</strong>
              </div>
            )}
            {evalResult && (
              <div className="detail-box">
                <strong>Evaluation Suite:</strong> <strong>{evalResult.passed} / {evalResult.total}</strong> checks passed.
              </div>
            )}
            <div className="detail-box">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>Pending Human-in-the-Loop Approvals ({pendingApprovals.length})</strong>
                <button type="button" className="btn btn-secondary btn-sm" onClick={loadApprovals}>Refresh</button>
              </div>
              {pendingApprovals.length === 0 ? (
                <p style={{ color: "#64748b", fontSize: "0.84rem", marginTop: 6 }}>No pending approval requests right now.</p>
              ) : (
                pendingApprovals.map((ap) => (
                  <div key={ap.approval_id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "8px 0", borderBottom: "1px solid #e2e8f0" }}>
                    <span style={{ fontSize: "0.84rem" }}><strong>{ap.approval_id}</strong> — {ap.action_type}</span>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button type="button" className="btn btn-primary btn-sm" onClick={() => runAction(() => MainApiService.decideApproval(ap.run_id, ap.approval_id, "approved"), () => loadApprovals(), "Approved")}>Approve</button>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => runAction(() => MainApiService.decideApproval(ap.run_id, ap.approval_id, "rejected"), () => loadApprovals(), "Rejected")}>Reject</button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </section>
      )}

      {/* ASSETS, MASKED CONSUMERS & AUDIT */}
      {activeTab === "assets" && (
        <div className="tables-stack">
          <section className="panel">
            <div className="panel-header"><h2>Feeders ({feeders.length})</h2></div>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Feeder</th><th>Name</th><th>Substation</th><th>Rated kVA</th><th>Latest kVA</th><th>Util %</th><th>Risk</th></tr></thead>
                <tbody>
                  {feeders.map((f) => {
                    const b = riskColor(f.latest_risk_band);
                    return (
                      <tr key={f.asset_id}>
                        <td className="id-cell">{f.asset_id}</td>
                        <td>{f.name}</td>
                        <td>{f.parent_id}</td>
                        <td>{f.rated_capacity_kva}</td>
                        <td>{f.latest_load_kva ?? "—"}</td>
                        <td>{f.latest_utilisation_pct ?? "—"}%</td>
                        <td><span className="status-badge" style={{ background: b.bg, color: b.color }}>{f.latest_risk_band || "—"}</span></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel">
            <div className="panel-header"><h2>Consumers Sample ({consumers.length} of {counts.consumers ?? 400}, Masked PII)</h2></div>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Service No.</th><th>Masked Name</th><th>Masked Contact</th><th>Feeder / DT</th><th>Area</th><th>Category</th></tr></thead>
                <tbody>
                  {consumers.slice(0, 25).map((c) => (
                    <tr key={c.service_number}>
                      <td className="id-cell">{c.service_number}</td>
                      <td>{c.masked_name}</td>
                      <td>{c.masked_contact}</td>
                      <td>{c.feeder_id} / {c.transformer_id}</td>
                      <td>{c.area}</td>
                      <td>{c.consumer_category}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel">
            <div className="panel-header"><h2>Maintenance ({maintenance.length}) &amp; Audit Trail ({auditLogs.length})</h2></div>
            <div className="panel-body">
              <div className="activity-list">
                {auditLogs.map((l) => (
                  <div key={l.id} className="activity-item">
                    <span className="activity-dot" />
                    <div>
                      <div className="activity-text"><strong>{l.actor_id} ({l.actor_role})</strong> — {l.action} {l.entity_id ? `(${l.entity_id})` : ""}</div>
                      <div className="activity-meta">{l.created_at}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
