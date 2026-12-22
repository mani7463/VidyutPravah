export const STORAGE_KEY = "vidyutpravah_react_state_v3";
export const SESSION_KEY = "vidyutpravah_react_session_v3";

export function createSeedState() {
  return {
    nextComplaintSeq: 1007,
    nextCustomerSeq: 10045823,
    nextEmployeeSeq: 203,
    customers: [
      {
        id: "MSN-10045821",
        name: "Ananya Sharma",
        email: "ananya.sharma@gridsaathi.in",
        demoPassword: "customer123",
        mobile: "+91 98765 43210",
        address: "42, Gayatri Estate, Kurnool, Andhra Pradesh - 518002",
      },
      {
        id: "MSN-10045822",
        name: "Rohan Mehta",
        email: "rohan.mehta@gridsaathi.in",
        demoPassword: "customer123",
        mobile: "+91 98111 22334",
        address: "18, Nandyal Road, C Camp, Kurnool, Andhra Pradesh - 518002",
      },
    ],
    employees: [
      {
        id: "EMP-201",
        name: "Rahul Verma",
        email: "rahul.verma@gridsaathi.in",
        demoPassword: "employee123",
        department: "Field Distribution – Kurnool North Zone",
        mobile: "+91 99001 44556",
      },
      {
        id: "EMP-202",
        name: "Priya Nair",
        email: "priya.nair@gridsaathi.in",
        demoPassword: "employee123",
        department: "Transformer Maintenance – Kurnool East Zone",
        mobile: "+91 99002 77889",
      },
    ],
    admins: [
      {
        id: "ADMIN-01",
        name: "Vikram Desai",
        email: "admin@gridsaathi.in",
        demoPassword: "admin123",
        designation: "Chief Grid Administrator",
      },
    ],
    complaints: [
      {
        id: "GS-2026-1001",
        customerId: "MSN-10045821",
        customerName: "Ananya Sharma",
        category: "Power Failure",
        description:
          "Frequent tripping of the main phase line during peak evening usage near Gayatri Estate.",
        location: "42, Gayatri Estate, Kurnool, Andhra Pradesh - 518002",
        lat: 15.8262,
        lng: 78.0419,
        dateFiled: "2026-12-20",
        dateSolved: null,
        status: "Submitted",
        assignedEmployeeId: "EMP-201",
      },
      {
        id: "GS-2026-1002",
        customerId: "MSN-10045821",
        customerName: "Ananya Sharma",
        category: "Voltage Fluctuation",
        description:
          "Voltage drops noticeably below 180V after 7 PM near Raj Vihar, causing appliances to flicker.",
        location: "Raj Vihar Circle, Kurnool, Andhra Pradesh - 518001",
        lat: 15.8304,
        lng: 78.0365,
        dateFiled: "2026-12-18",
        dateSolved: null,
        status: "In Progress",
        assignedEmployeeId: "EMP-201",
      },
      {
        id: "GS-2026-1003",
        customerId: "MSN-10045821",
        customerName: "Ananya Sharma",
        category: "Transformer Issue",
        description:
          "Overhead feeder transformer humming loudly and overheating near Budhawarpet.",
        location: "Budhawarpet Main Road, Kurnool, Andhra Pradesh - 518002",
        lat: 15.8331,
        lng: 78.0462,
        dateFiled: "2026-12-10",
        dateSolved: "2026-12-13",
        status: "Resolved",
        assignedEmployeeId: "EMP-201",
      },
      {
        id: "GS-2026-1004",
        customerId: "MSN-10045821",
        customerName: "Ananya Sharma",
        category: "Voltage Fluctuation",
        description:
          "Intermittent dim lighting and weak power flow reported near Ballari Chowrasta.",
        location: "Ballari Chowrasta, Kurnool, Andhra Pradesh - 518003",
        lat: 15.8246,
        lng: 78.0309,
        dateFiled: "2026-12-19",
        dateSolved: null,
        status: "Under Review",
        assignedEmployeeId: "EMP-201",
      },
      {
        id: "GS-2026-1005",
        customerId: "MSN-10045822",
        customerName: "Rohan Mehta",
        category: "Power Failure",
        description:
          "Recurring overload shutdowns on Feeder-7 affecting residential blocks in C Camp.",
        location: "18, Nandyal Road, C Camp, Kurnool, Andhra Pradesh - 518002",
        lat: 15.8172,
        lng: 78.0382,
        dateFiled: "2026-12-17",
        dateSolved: null,
        status: "In Progress",
        assignedEmployeeId: "EMP-202",
      },
      {
        id: "GS-2026-1006",
        customerId: "MSN-10045822",
        customerName: "Rohan Mehta",
        category: "Voltage Fluctuation",
        description:
          "Low voltage fluctuation detected in Phase B connection near Kallur junction box #12.",
        location: "Kallur Estate, Kurnool, Andhra Pradesh - 518003",
        lat: 15.8205,
        lng: 78.0176,
        dateFiled: "2026-12-08",
        dateSolved: "2026-12-11",
        status: "Resolved",
        assignedEmployeeId: "EMP-202",
      },
    ],
    activityLog: [
      {
        id: "ACT-1",
        timestamp: "2026-12-20 10:15",
        actor: "Ananya Sharma (Customer)",
        message: "Filed complaint GS-2026-1001 (Power Failure).",
      },
      {
        id: "ACT-2",
        timestamp: "2026-12-19 14:40",
        actor: "Rahul Verma (EMP-201)",
        message: "Updated complaint GS-2026-1004 status to Under Review.",
      },
      {
        id: "ACT-3",
        timestamp: "2026-12-18 16:05",
        actor: "Rahul Verma (EMP-201)",
        message: "Updated complaint GS-2026-1002 status to In Progress.",
      },
      {
        id: "ACT-4",
        timestamp: "2026-12-13 17:30",
        actor: "Rahul Verma (EMP-201)",
        message: "Marked complaint GS-2026-1003 as Resolved.",
      },
    ],
  };
}

export const StorageService = {
  load() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) {
        const seed = createSeedState();
        this.save(seed);
        return seed;
      }
      const parsed = JSON.parse(raw);
      if (!parsed || !Array.isArray(parsed.complaints) || !Array.isArray(parsed.customers)) {
        throw new Error("Invalid state shape");
      }
      return parsed;
    } catch {
      const seed = createSeedState();
      this.save(seed);
      return seed;
    }
  },
  save(state) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  },
  reset() {
    const seed = createSeedState();
    this.save(seed);
    return seed;
  },
  loadSession() {
    try {
      const raw = sessionStorage.getItem(SESSION_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  },
  saveSession(session) {
    if (!session) {
      sessionStorage.removeItem(SESSION_KEY);
    } else {
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
    }
  },
};
