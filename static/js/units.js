/**
 * Unit labels, formatting, and live form preview helpers.
 */

export function unitLabels(unitSystem) {
  if (unitSystem === "metric") {
    return {
      system: "metric",
      dist: "km",
      vol: "L",
      eff: "L/100km",
      effAlt: "km/L",
      pricePerVol: "$/L",
      costPerDist: "$/km",
      lowerIsBetter: true,
    };
  }
  return {
    system: "imperial",
    dist: "mi",
    vol: "gal",
    eff: "MPG",
    effAlt: "L/100km",
    pricePerVol: "$/gal",
    costPerDist: "$/mi",
    lowerIsBetter: false,
  };
}

export function fmtNum(value, decimals = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  return Number(value).toLocaleString(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function fmtInt(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  return Math.round(Number(value)).toLocaleString();
}

export function fmtMoney(value, decimals = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  return "$" + Number(value).toLocaleString(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function fmtDate(isoDate) {
  if (!isoDate) return "—";
  const parts = String(isoDate).split("-");
  if (parts.length !== 3) return String(isoDate);
  const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  return dt.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function fmtShortDate(isoDate) {
  if (!isoDate) return "";
  const parts = String(isoDate).split("-");
  if (parts.length !== 3) return String(isoDate);
  const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  return dt.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function fmtMonth(ym) {
  if (!ym) return "";
  const [y, m] = String(ym).split("-");
  const dt = new Date(Number(y), Number(m) - 1, 1);
  return dt.toLocaleDateString(undefined, { month: "short", year: "2-digit" });
}

export function todayIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function vehicleFullTitle(vehicle) {
  if (!vehicle) return "Vehicle";
  return vehicle.name;
}

export function vehicleDescriptor(vehicle) {
  if (!vehicle) return "";
  const parts = [vehicle.year, vehicle.make, vehicle.model].filter(Boolean);
  return parts.join(" ");
}

export function warningText(code) {
  if (code === "odometer_decreased") return "Odometer is lower than a previous entry.";
  if (code === "trip_mismatch") return "Trip distance differs noticeably from the odometer change.";
  if (code === "unusual_efficiency") return "Efficiency is outside the typical range (5–150 MPG).";
  return "Check this entry.";
}
