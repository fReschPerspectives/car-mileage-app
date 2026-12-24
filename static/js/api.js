/**
 * Minimal same-origin API client with CSRF header protection.
 */

const CSRF_HEADER = { "X-Requested-With": "mileage-app" };

async function request(path, { method = "GET", body = undefined } = {}) {
  const headers = { Accept: "application/json" };
  if (method !== "GET" && method !== "HEAD") {
    headers["X-Requested-With"] = CSRF_HEADER["X-Requested-With"];
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
  }

  const res = await fetch(path, {
    method,
    headers,
    credentials: "same-origin",
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  let data = null;
  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await res.json();
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    if (data && data.detail) {
      if (typeof data.detail === "string") {
        message = data.detail;
      } else if (Array.isArray(data.detail) && data.detail[0]?.msg) {
        message = data.detail[0].msg.replace(/^Value error,\s*/i, "");
      }
    }
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }

  return data;
}

export const api = {
  getSettings: () => request("/api/settings"),
  setUnitSystem: (unitSystem) =>
    request("/api/settings", { method: "PUT", body: { unit_system: unitSystem } }),

  listVehicles: () => request("/api/vehicles"),
  createVehicle: (payload) =>
    request("/api/vehicles", { method: "POST", body: payload }),
  updateVehicle: (id, payload) =>
    request(`/api/vehicles/${id}`, { method: "PUT", body: payload }),
  setPrimaryVehicle: (id) =>
    request(`/api/vehicles/${id}/primary`, { method: "POST" }),
  deleteVehicle: (id) =>
    request(`/api/vehicles/${id}`, { method: "DELETE" }),

  getSummary: ({ vehicleId, range, units }) => {
    const params = new URLSearchParams({ range });
    if (vehicleId) params.set("vehicle_id", String(vehicleId));
    if (units) params.set("units", units);
    return request(`/api/summary?${params.toString()}`);
  },

  listFillups: ({ vehicleId, units, sort, q }) => {
    const params = new URLSearchParams();
    if (vehicleId) params.set("vehicle_id", String(vehicleId));
    if (units) params.set("units", units);
    if (sort) params.set("sort", sort);
    if (q) params.set("q", q);
    return request(`/api/fillups?${params.toString()}`);
  },
  createFillup: (payload) =>
    request("/api/fillups", { method: "POST", body: payload }),
  updateFillup: (id, payload) =>
    request(`/api/fillups/${id}`, { method: "PUT", body: payload }),
  deleteFillup: (id) =>
    request(`/api/fillups/${id}`, { method: "DELETE" }),

  listMaintenance: ({ vehicleId, units, category, q }) => {
    const params = new URLSearchParams();
    if (vehicleId) params.set("vehicle_id", String(vehicleId));
    if (units) params.set("units", units);
    if (category) params.set("category", category);
    if (q) params.set("q", q);
    return request(`/api/maintenance?${params.toString()}`);
  },
  createMaintenance: (payload) =>
    request("/api/maintenance", { method: "POST", body: payload }),
  updateMaintenance: (id, payload) =>
    request(`/api/maintenance/${id}`, { method: "PUT", body: payload }),
  deleteMaintenance: (id) =>
    request(`/api/maintenance/${id}`, { method: "DELETE" }),
};
