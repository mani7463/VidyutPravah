export function todayISO() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function nowTimestamp() {
  const now = new Date();
  const date = todayISO();
  const hh = String(now.getHours()).padStart(2, "0");
  const mm = String(now.getMinutes()).padStart(2, "0");
  return `${date} ${hh}:${mm}`;
}

export function formatDate(iso) {
  if (!iso) return "—";
  const parts = iso.split("-");
  if (parts.length !== 3) return iso;
  const months = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
  ];
  const monthName = months[Number(parts[1]) - 1] || parts[1];
  return `${parts[2]} ${monthName} ${parts[0]}`;
}

export function getStatusSlug(status) {
  return status.toLowerCase().replace(/\s+/g, "-");
}

export function getCategoryClass(category) {
  const classMap = {
    "Power Failure": "category-power-failure",
    "Voltage Fluctuation": "category-voltage",
    "Transformer Issue": "category-transformer",
  };
  return classMap[category] || "category-power-failure";
}

export function getEmployeeName(employees, empId) {
  const emp = employees.find((e) => e.id === empId);
  return emp ? emp.name : "Unassigned";
}

export function geocodeAddress(address = "") {
  const text = address.toLowerCase();
  const hubs = [
    { match: ["nandyal road", "nandyal checkpost", "checkpost"], lat: 15.8148, lng: 78.0558 },
    { match: ["ballari", "bellary", "chowrasta"], lat: 15.8246, lng: 78.0309 },
    { match: ["budhawarpet", "budhawarpeta"], lat: 15.8331, lng: 78.0462 },
    { match: ["c camp", "c-camp"], lat: 15.8172, lng: 78.0382 },
    { match: ["b camp", "b-camp"], lat: 15.8195, lng: 78.0492 },
    { match: ["kallur"], lat: 15.8205, lng: 78.0176 },
    { match: ["santosh nagar"], lat: 15.8115, lng: 78.0425 },
    { match: ["joharapuram"], lat: 15.8415, lng: 78.0274 },
    { match: ["gayatri estate"], lat: 15.8262, lng: 78.0419 },
    { match: ["raj vihar"], lat: 15.8304, lng: 78.0365 },
    { match: ["orvakal"], lat: 15.6967, lng: 78.1516 },
    { match: ["kurnool", "andhra pradesh"], lat: 15.8281, lng: 78.0373 },
  ];

  let base = { lat: 15.8281, lng: 78.0373 }; // Kurnool, Andhra Pradesh center
  for (const hub of hubs) {
    if (hub.match.some((kw) => text.includes(kw))) {
      base = { lat: hub.lat, lng: hub.lng };
      break;
    }
  }

  // Deterministic small offset from address characters so pins don't overlap identically
  let hash = 0;
  for (let i = 0; i < text.length; i++) {
    hash = (hash * 31 + text.charCodeAt(i)) % 1000;
  }
  const latOffset = ((hash % 40) - 20) * 0.00035;
  const lngOffset = (((hash >> 3) % 40) - 20) * 0.00035;

  return {
    lat: Number((base.lat + latOffset).toFixed(5)),
    lng: Number((base.lng + lngOffset).toFixed(5)),
  };
}
