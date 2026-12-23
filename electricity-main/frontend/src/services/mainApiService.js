import { API_CONFIG } from "../constants/config";
import { apiRequest } from "./apiClient";

const EP = API_CONFIG.ENDPOINTS;

export const MainApiService = {
  // Dashboard & Assets
  getDashboard: () => apiRequest(EP.dashboard),
  getFeeders: () => apiRequest(EP.feeders),
  getTransformers: (feederId) =>
    apiRequest(`${EP.transformers}${feederId ? `?feeder_id=${encodeURIComponent(feederId)}` : ""}`),
  getSubstations: () => apiRequest(EP.substations),
  getAssetTelemetry: (assetId, limit = 168) =>
    apiRequest(`${EP.assets}/${encodeURIComponent(assetId)}/telemetry?limit=${limit}`),

  // Consumer
  getMyProfile: () => apiRequest(EP.consumersMe),
  listConsumersMasked: (q = "", limit = 100) =>
    apiRequest(`${EP.consumers}?limit=${limit}${q ? `&q=${encodeURIComponent(q)}` : ""}`),

  // Complaints
  getMyComplaints: () => apiRequest(EP.complaintsMine),
  listComplaints: (params = {}) => {
    const qs = new URLSearchParams(params).toString();
    return apiRequest(`${EP.complaints}${qs ? `?${qs}` : ""}`);
  },
  submitComplaint: (payload) =>
    apiRequest(EP.complaints, { method: "POST", body: JSON.stringify(payload) }),
  updateComplaintStatus: (complaintId, payload) =>
    apiRequest(`${EP.complaints}/${encodeURIComponent(complaintId)}/status`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getComplaintGuidelines: (complaintId) =>
    apiRequest(`${EP.complaints}/${encodeURIComponent(complaintId)}/guidelines`),
  refreshComplaintGuidelines: (complaintId) =>
    apiRequest(`${EP.complaints}/${encodeURIComponent(complaintId)}/guidelines/refresh`, {
      method: "POST",
    }),
  addComplaintObservation: (complaintId, observation) =>
    apiRequest(`${EP.complaints}/${encodeURIComponent(complaintId)}/observations`, {
      method: "POST",
      body: JSON.stringify({ observation }),
    }),
  clusterComplaints: (feederId) =>
    apiRequest(
      `${EP.complaintsCluster}${feederId ? `?feeder_id=${encodeURIComponent(feederId)}` : ""}`,
      { method: "POST" }
    ),

  // Outages & Inspections (TEST-22 restoration gate)
  listOutages: (limit = 100) => apiRequest(`${EP.outages}?limit=${limit}`),
  logInspection: (eventId, payload) =>
    apiRequest(`${EP.outages}/${encodeURIComponent(eventId)}/inspections`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  approveRestoration: (eventId, payload) =>
    apiRequest(`${EP.outages}/${encodeURIComponent(eventId)}/approve-restoration`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Forecasting & Overload Mitigation
  forecastFeeder: (payload) =>
    apiRequest(EP.forecastFeeder, { method: "POST", body: JSON.stringify(payload) }),
  forecastTransformer: (payload) =>
    apiRequest(EP.forecastTransformer, { method: "POST", body: JSON.stringify(payload) }),
  overloadMitigation: (payload) =>
    apiRequest(EP.overloadMitigation, { method: "POST", body: JSON.stringify(payload) }),
  runWhatIf: (payload) =>
    apiRequest(EP.whatIf, { method: "POST", body: JSON.stringify(payload) }),

  // AI Agents, Meter Health, F-12, Evals & Approvals
  getAssistantStatus: () => apiRequest(EP.assistantStatus),
  coordinatePS03: (payload) =>
    apiRequest(EP.assistantCoordinate, { method: "POST", body: JSON.stringify(payload) }),
  runMeterHealth: (payload = {}) =>
    apiRequest(EP.meterHealth, { method: "POST", body: JSON.stringify(payload) }),
  analyzeF12: () => apiRequest(EP.f12, { method: "POST" }),
  runEvaluations: () => apiRequest(EP.evaluations),
  getModelsStatus: () => apiRequest(EP.models),
  listAgentRuns: (limit = 20) => apiRequest(`${EP.runs}?limit=${limit}`),
  listPendingApprovals: () => apiRequest(EP.approvalsPending),
  decideApproval: (runId, approvalId, decision, notes = "") =>
    apiRequest(
      `${EP.runs}/${encodeURIComponent(runId)}/approvals/${encodeURIComponent(approvalId)}`,
      { method: "POST", body: JSON.stringify({ decision, notes }) }
    ),

  // Consumer / Knowledge Assistant / Tasks
  askKnowledge: (payload) =>
    apiRequest("/assistant/ask-knowledge", { method: "POST", body: JSON.stringify(payload) }),
  listMyTasks: () => apiRequest("/tasks/mine"),
  updateTaskStatus: (taskId, status) =>
    apiRequest(`/tasks/${encodeURIComponent(taskId)}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),

  // Admin Ops & Centralized RAG Ingestion
  getNetworkMap: (params = {}) => {
    const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v));
    const qs = new URLSearchParams(clean).toString();
    return apiRequest(`/map/network${qs ? `?${qs}` : ""}`);
  },
  listRagDocuments: () => apiRequest(EP.adminRagDocs),
  uploadRagDocument: (formData) =>
    apiRequest(EP.adminRagUpload, { method: "POST", body: formData }),
  deleteRagDocument: (documentId) =>
    apiRequest(`${EP.adminRagDocs}/${encodeURIComponent(documentId)}`, { method: "DELETE" }),
  askRagKnowledge: (payload) =>
    apiRequest("/admin/rag/ask", { method: "POST", body: JSON.stringify(payload) }),
  retrieveRag: (payload) =>
    apiRequest(EP.adminRagRetrieve, { method: "POST", body: JSON.stringify(payload) }),
  listEmployees: () => apiRequest(EP.adminEmployees),
  listAlerts: (limit = 100) => apiRequest(`${EP.adminAlerts}?limit=${limit}`),
  listMaintenance: () => apiRequest(EP.adminMaintenance),
  listTasks: () => apiRequest(EP.adminTasks),
  createTask: (payload) =>
    apiRequest(EP.adminTasks, { method: "POST", body: JSON.stringify(payload) }),
  listAuditLogs: (limit = 60) => apiRequest(`${EP.adminAuditLogs}?limit=${limit}`),
};
