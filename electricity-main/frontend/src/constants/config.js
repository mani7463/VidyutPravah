export const COMPLAINT_STATUSES = ["OPEN", "UNDER_REVIEW", "IN_PROGRESS", "RESOLVED"];

export const COMPLAINT_CATEGORIES = [
  "POWER_CUT",
  "LOW_VOLTAGE",
  "TRANSFORMER_FAULT",
  "VOLTAGE_FLUCTUATION",
  "METER_ISSUE",
  "PLANNED_SHUTDOWN",
];

export const COMPLAINT_LANGUAGES = ["English", "Telugu", "Romanized Telugu"];

export const RAG_UPLOAD_CATEGORIES = [
  { key: "guidelines", label: "Guidelines" },
  { key: "predictive_measures", label: "Predictive Measures" },
  { key: "procedures", label: "Procedures" },
  { key: "safety", label: "Safety" },
  { key: "communication", label: "Communication" },
  { key: "feeder_operations", label: "Feeder Operations" },
  { key: "outage_measurements", label: "Outage Measurements" },
  { key: "escalation", label: "Escalation Rules" },
];

export const ROLE_META = {
  customer: {
    label: "Consumer",
    title: "Consumer Login",
    subtitle: "Login with your Service Number (KUR-MTR-000001..000400) to file & track complaints.",
    idLabel: "Service Number",
    idPlaceholder: "e.g. KUR-MTR-000001",
    demoUser: "KUR-MTR-000001",
    demoPass: "consumer123",
  },
  employee: {
    label: "Employee",
    title: "Employee Login",
    subtitle: "Inspect assigned complaints, log field verification, and update statuses.",
    idLabel: "Employee ID",
    idPlaceholder: "e.g. EMP-001",
    demoUser: "EMP-001",
    demoPass: "employee123",
  },
  administrator: {
    label: "Administrator",
    title: "Administrator Login",
    subtitle: "Demand forecasts, overload mitigation, RAG document ingestion, and approvals.",
    idLabel: "Admin ID / Email",
    idPlaceholder: "e.g. ADM-001",
    demoUser: "ADM-001",
    demoPass: "admin123",
  },
};

export const API_CONFIG = {
  BASE_URL: import.meta.env?.VITE_API_BASE_URL || "/api/v1",
  ENDPOINTS: {
    auth: {
      customer: "/auth/consumer/login",
      employee: "/auth/employee/login",
      administrator: "/auth/admin/login",
      me: "/auth/me",
    },
    dashboard: "/dashboard",
    consumersMe: "/consumers/me",
    consumers: "/consumers",
    complaints: "/complaints",
    complaintsMine: "/complaints/mine",
    complaintsCluster: "/complaints/cluster",
    outages: "/outages",
    assets: "/assets",
    feeders: "/assets/feeders",
    transformers: "/assets/transformers",
    substations: "/assets/substations",
    forecastFeeder: "/forecasts/feeder",
    forecastTransformer: "/forecasts/transformer",
    overloadMitigation: "/forecasts/overload-mitigation",
    whatIf: "/forecasts/what-if",
    assistantStatus: "/assistant/status",
    assistantCoordinate: "/assistant/coordinate",
    meterHealth: "/assistant/meter-health",
    f12: "/assistant/f12",
    evaluations: "/assistant/evaluations",
    models: "/assistant/models",
    runs: "/assistant/runs",
    approvalsPending: "/assistant/approvals/pending",
    adminRagDocs: "/admin/rag/documents",
    adminRagUpload: "/admin/rag/documents/upload",
    adminRagRetrieve: "/admin/rag/retrieve",
    adminEmployees: "/admin/employees",
    adminAlerts: "/admin/alerts",
    adminMaintenance: "/admin/maintenance",
    adminTasks: "/admin/tasks",
    adminAuditLogs: "/admin/audit-logs",
    adminDemoScenarios: "/admin/demo-scenarios",
  },
};
