/**
 * Main client controller for Odometer.
 * All DOM updates use safe element builders (no innerHTML / no inline scripts/styles).
 */

import { api } from "./api.js";
import { renderLineChart, renderMonthlySpendChart } from "./charts.js";
import { clear, el, icon } from "./dom.js";
import {
  fmtDate,
  fmtInt,
  fmtMoney,
  fmtNum,
  todayIso,
  unitLabels,
  vehicleDescriptor,
  warningText,
} from "./units.js";

const THEME_KEY = "odometer_theme";

const state = {
  unitSystem: "imperial",
  range: "all",
  activeTab: "fillups",
  chartMode: "price",
  categories: [],
  vehicles: [],
  activeVehicleId: null,
  summary: null,
  fillups: [],
  maintenance: [],
  fillupSort: "date_desc",
  fillupSearch: "",
  maintenanceCategory: "",
  maintenanceSearch: "",
  editingFillupId: null,
  editingMaintenanceId: null,
  editingVehicleId: null,
  confirmResolver: null,
  openDrawerId: null,
};

const $ = (id) => document.getElementById(id);

function initTheme() {
  let saved = null;
  try {
    saved = localStorage.getItem(THEME_KEY);
  } catch {
    saved = null;
  }
  const prefersDark =
    window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  const theme = saved === "dark" || saved === "light" ? saved : prefersDark ? "dark" : "light";
  applyTheme(theme);
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  const btn = $("theme-toggle-btn");
  clear(btn);
  btn.appendChild(icon(theme === "dark" ? "sun" : "moon"));
  btn.setAttribute("title", theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    // Ignore storage errors
  }
}

function initStaticIcons() {
  $("brand-icon").appendChild(icon("gauge"));
  $("vehicle-trigger-star").appendChild(icon("starFilled"));
  $("vehicle-trigger-chevron").appendChild(icon("chevronDown"));
  $("add-maint-icon").appendChild(icon("wrench"));
  $("add-fill-icon").appendChild(icon("plus"));
  $("close-fillup-drawer").appendChild(icon("x"));
  $("close-maintenance-drawer").appendChild(icon("x"));
  $("close-vehicles-drawer").appendChild(icon("x"));
}

function showToast(message, isError = false) {
  const stack = $("toast-stack");
  const toast = el("div", {
    class: isError ? "toast toast-error" : "toast",
    role: "status",
    text: message,
  });
  stack.appendChild(toast);
  window.setTimeout(() => {
    toast.remove();
  }, isError ? 4500 : 2800);
}

function activeVehicle() {
  return (
    state.vehicles.find((v) => v.id === state.activeVehicleId) ||
    state.vehicles.find((v) => v.is_primary) ||
    state.vehicles[0] ||
    null
  );
}

function setActiveUnitControls() {
  $("unit-imperial-btn").classList.toggle("active", state.unitSystem === "imperial");
  $("unit-metric-btn").classList.toggle("active", state.unitSystem === "metric");
  const u = unitLabels(state.unitSystem);
  $("fillup-odometer-label").textContent = `Overall Odometer (${u.dist})`;
  $("fillup-trip-label").textContent = `Trip Distance (${u.dist})`;
  $("fillup-fuel-label").textContent = `Fuel Amount (${u.vol})`;
  $("maint-odometer-label").textContent = `Odometer (${u.dist})`;
}

function updateExportLinks() {
  const v = activeVehicle();
  if (!v) return;
  const qs = `vehicle_id=${encodeURIComponent(v.id)}&units=${encodeURIComponent(state.unitSystem)}`;
  $("export-fillups-link").setAttribute("href", `/api/export/fillups.csv?${qs}`);
  $("export-maintenance-link").setAttribute("href", `/api/export/maintenance.csv?${qs}`);
}

function populateCategoryOptions() {
  const filterSelect = $("maintenance-category-filter");
  const formSelect = $("maint-category");
  const currentFilter = filterSelect.value;

  clear(filterSelect);
  filterSelect.appendChild(el("option", { value: "", text: "All categories" }));

  clear(formSelect);
  formSelect.appendChild(el("option", { value: "", text: "None" }));

  for (const cat of state.categories) {
    filterSelect.appendChild(el("option", { value: cat, text: cat }));
    formSelect.appendChild(el("option", { value: cat, text: cat }));
  }
  filterSelect.value = currentFilter;
}

function populateVehicleSelects() {
  for (const selectId of ["fillup-vehicle", "maint-vehicle"]) {
    const sel = $(selectId);
    const prev = Number(sel.value);
    clear(sel);
    for (const v of state.vehicles) {
      const label = v.is_primary ? `${v.name} (Primary)` : v.name;
      sel.appendChild(el("option", { value: String(v.id), text: label }));
    }
    if (state.vehicles.some((v) => v.id === prev)) {
      sel.value = String(prev);
    } else if (state.activeVehicleId) {
      sel.value = String(state.activeVehicleId);
    }
  }
}

function renderVehicleHeaderAndDropdown() {
  const current = activeVehicle();
  if (!current) return;

  $("vehicle-trigger-label").textContent = current.name;
  $("vehicle-trigger-star").hidden = !current.is_primary;
  $("vehicle-heading").textContent = current.name;

  const u = unitLabels(state.unitSystem);
  const parts = [];
  const desc = vehicleDescriptor(current);
  if (desc) parts.push(desc);
  if (current.is_primary) parts.push("Primary vehicle");
  const lastOdo = state.summary?.kpis?.last_odometer;
  if (lastOdo !== null && lastOdo !== undefined) {
    parts.push(`Last reading ${fmtNum(lastOdo, 0)} ${u.dist}`);
  }
  $("vehicle-meta").textContent = parts.join(" · ");

  const menu = $("vehicle-dropdown");
  clear(menu);
  for (const v of state.vehicles) {
    const subParts = [];
    const d = vehicleDescriptor(v);
    if (d) subParts.push(d);
    subParts.push(`${v.fillup_count} fill-ups`);
    if (v.is_primary) subParts.push("Primary");

    const item = el(
      "button",
      {
        type: "button",
        role: "menuitem",
        class: v.id === current.id ? "dropdown-item active" : "dropdown-item",
        onclick: () => {
          closeVehicleDropdown();
          if (v.id !== state.activeVehicleId) {
            state.activeVehicleId = v.id;
            refreshAll();
          }
        },
      },
      [
        el("span", { class: "dropdown-item-main" }, [
          el("span", { class: "dropdown-item-title", text: v.name }),
          el("span", { class: "dropdown-item-sub", text: subParts.join(" · ") }),
        ]),
        v.is_primary ? icon("starFilled") : null,
      ]
    );
    menu.appendChild(item);
  }

  menu.appendChild(el("div", { class: "dropdown-divider" }));
  menu.appendChild(
    el(
      "button",
      {
        type: "button",
        role: "menuitem",
        class: "dropdown-item dropdown-action",
        onclick: () => {
          closeVehicleDropdown();
          openVehiclesDrawer();
        },
      },
      [el("span", { text: "Manage vehicles…" })]
    )
  );
}

function renderKpis() {
  const grid = $("kpi-grid");
  clear(grid);
  const u = unitLabels(state.unitSystem);
  const k = state.summary?.kpis || {};
  const counts = state.summary?.counts || {};

  let trendBadge = null;
  if (k.efficiency_delta !== null && k.efficiency_delta !== undefined && k.efficiency_delta !== 0) {
    const improved = u.lowerIsBetter ? k.efficiency_delta < 0 : k.efficiency_delta > 0;
    const sign = k.efficiency_delta > 0 ? "+" : "";
    const arrow = k.efficiency_delta > 0 ? "↑" : "↓";
    trendBadge = el("span", {
      class: improved ? "badge badge-good" : "badge badge-warn",
      title: "Latest full tank compared to previous full tank",
      text: `${arrow} ${sign}${fmtNum(k.efficiency_delta, 1)}`,
    });
  }

  const effSub =
    k.avg_efficiency_alt !== null && k.avg_efficiency_alt !== undefined
      ? `≈ ${fmtNum(k.avg_efficiency_alt, 2)} ${u.effAlt} · ${counts.efficiency_samples || 0} tanks`
      : "Needs 1+ trip or 2 odometer readings";

  const card1 = el("div", { class: "kpi-card" }, [
    el("div", { class: "kpi-top" }, [
      el("span", { class: "kpi-label", text: "Avg Efficiency" }),
      trendBadge,
    ]),
    el("div", { class: "kpi-value" }, [
      el("span", { text: k.avg_efficiency !== null && k.avg_efficiency !== undefined ? fmtNum(k.avg_efficiency, u.system === "metric" ? 2 : 1) : "—" }),
      el("span", { class: "kpi-unit", text: u.eff }),
    ]),
    el("div", { class: "kpi-sub", text: effSub }),
  ]);

  const card2 = el("div", { class: "kpi-card" }, [
    el("div", { class: "kpi-top" }, [
      el("span", { class: "kpi-label", text: `Cost / ${u.dist}` }),
    ]),
    el("div", { class: "kpi-value" }, [
      el("span", { text: k.avg_cost_per_distance !== null && k.avg_cost_per_distance !== undefined ? fmtMoney(k.avg_cost_per_distance, 3) : "—" }),
      el("span", { class: "kpi-unit", text: `/ ${u.dist}` }),
    ]),
    el("div", {
      class: "kpi-sub",
      text:
        k.total_distance > 0
          ? `${fmtNum(k.total_distance, 0)} ${u.dist} tracked`
          : "No distance tracked in range",
    }),
  ]);

  const card3 = el("div", { class: "kpi-card" }, [
    el("div", { class: "kpi-top" }, [
      el("span", { class: "kpi-label", text: "Avg Fuel Price" }),
    ]),
    el("div", { class: "kpi-value" }, [
      el("span", { text: k.avg_price_per_unit !== null && k.avg_price_per_unit !== undefined ? fmtMoney(k.avg_price_per_unit, 3) : "—" }),
      el("span", { class: "kpi-unit", text: `/ ${u.vol}` }),
    ]),
    el("div", {
      class: "kpi-sub",
      text:
        k.total_fuel_amount > 0
          ? `${fmtNum(k.total_fuel_amount, 1)} ${u.vol} across ${counts.fillups || 0} fills`
          : "No fill-ups in range",
    }),
  ]);

  const card4 = el("div", { class: "kpi-card" }, [
    el("div", { class: "kpi-top" }, [
      el("span", { class: "kpi-label", text: "Total Spend" }),
    ]),
    el("div", { class: "kpi-value" }, [
      el("span", { text: fmtMoney(k.total_spend || 0, 2) }),
    ]),
    el("div", {
      class: "kpi-sub",
      text: `Fuel ${fmtMoney(k.total_fuel_spend || 0)} · Service ${fmtMoney(k.total_maintenance_spend || 0)}`,
    }),
  ]);

  grid.append(card1, card2, card3, card4);
}

function renderCharts() {
  const u = unitLabels(state.unitSystem);
  const k = state.summary?.kpis || {};
  const charts = state.summary?.charts || { efficiency: [], price: [], monthly: [] };

  $("eff-chart-title").textContent = `Fuel Efficiency (${u.eff})`;
  $("eff-chart-subtitle").textContent = u.lowerIsBetter
    ? "Lower is better · Hover or focus any point for details"
    : "Higher is better · Hover or focus any point for details";

  const statPill = $("eff-chart-stat");
  if (k.best_efficiency !== null && k.best_efficiency !== undefined) {
    statPill.textContent = `Best: ${fmtNum(k.best_efficiency, u.system === "metric" ? 2 : 1)} ${u.eff}`;
    statPill.hidden = false;
  } else {
    statPill.hidden = true;
  }

  renderLineChart($("efficiency-chart"), {
    series: charts.efficiency.map((p) => ({ ...p, value: p.efficiency })),
    variant: "primary",
    avgValue: k.avg_efficiency,
    avgLabel:
      k.avg_efficiency !== null && k.avg_efficiency !== undefined
        ? `Avg ${fmtNum(k.avg_efficiency, u.system === "metric" ? 2 : 1)}`
        : null,
    formatY: (v) => fmtNum(v, 1),
    emptyTitle: "Waiting for efficiency data",
    emptySubtitle:
      "Add a trip distance, or log two odometer readings, to plot mileage over time.",
    tooltipFor: (d) => ({
      title: `${fmtDate(d.date)} · ${fmtNum(d.efficiency, u.system === "metric" ? 2 : 1)} ${u.eff}`,
      rows: [
        `${fmtNum(d.trip_distance, 1)} ${u.dist} · ${fmtNum(d.fuel_amount, 2)} ${u.vol} (${fmtMoney(d.total_cost)})`,
        u.system === "metric"
          ? `${fmtNum(d.km_per_l, 2)} km/L${d.station ? " · " + d.station : ""}`
          : `${fmtNum(d.l_per_100km, 2)} L/100km${d.station ? " · " + d.station : ""}`,
      ],
    }),
  });

  $("chart-mode-price").classList.toggle("active", state.chartMode === "price");
  $("chart-mode-monthly").classList.toggle("active", state.chartMode === "monthly");

  const secContainer = $("secondary-chart");
  if (state.chartMode === "monthly") {
    $("sec-chart-title").textContent = "Monthly Spend";
    $("sec-chart-subtitle").textContent = "Fuel and maintenance totals by month";
    renderMonthlySpendChart(secContainer, charts.monthly, u.dist);
  } else {
    $("sec-chart-title").textContent = `Fuel Price (${u.pricePerVol})`;
    $("sec-chart-subtitle").textContent = `Cost per ${u.vol} across fill-ups`;
    renderLineChart(secContainer, {
      series: charts.price.map((p) => ({ ...p, value: p.price_per_unit })),
      variant: "secondary",
      avgValue: k.avg_price_per_unit,
      avgLabel:
        k.avg_price_per_unit !== null && k.avg_price_per_unit !== undefined
          ? `Avg ${fmtMoney(k.avg_price_per_unit, 2)}`
          : null,
      formatY: (v) => fmtMoney(v, 2),
      emptyTitle: "No fill-up prices yet",
      emptySubtitle: "Log your first tank to track fuel price trends over time.",
      tooltipFor: (d) => ({
        title: `${fmtDate(d.date)} · ${fmtMoney(d.price_per_unit, 3)} / ${u.vol}`,
        rows: [
          `${fmtNum(d.fuel_amount, 2)} ${u.vol} · Total ${fmtMoney(d.total_cost)}`,
          d.station ? d.station : "No station recorded",
        ],
      }),
    });
  }
}

function renderFillups() {
  const container = $("fillups-content");
  clear(container);
  const u = unitLabels(state.unitSystem);
  $("fillups-count-badge").textContent = String(state.summary?.counts?.total_fillups ?? state.fillups.length);

  if (state.fillups.length === 0) {
    const isFiltered = Boolean(state.fillupSearch.trim());
    container.appendChild(
      el("div", { class: "empty-state" }, [
        el("span", { class: "empty-state-icon" }, [icon("fuel")]),
        el("div", {
          class: "empty-state-title",
          text: isFiltered ? "No matching fill-ups" : "No fill-ups logged yet",
        }),
        el("div", {
          class: "empty-state-text",
          text: isFiltered
            ? "Try clearing your search term."
            : "Log your first tank to start tracking mileage, fuel economy, and spending.",
        }),
        isFiltered
          ? null
          : el("button", {
              type: "button",
              class: "btn btn-primary",
              text: "Log first fill-up",
              onclick: () => openFillupDrawer(),
            }),
      ])
    );
    return;
  }

  const effCellContent = (item) => {
    const nodes = [];
    if (item.partial_pending) {
      nodes.push(el("span", { class: "badge badge-neutral", text: "Partial" }));
    } else if (item.efficiency !== null && item.efficiency !== undefined) {
      nodes.push(
        el("span", {
          class: "cell-primary",
          text: `${fmtNum(item.efficiency, u.system === "metric" ? 2 : 1)} ${u.eff}`,
        })
      );
      if (item.includes_partial) {
        nodes.push(
          el("span", {
            class: "badge badge-accent",
            title: "Combined with previous partial fill-up(s)",
            text: "+ partial",
          })
        );
      }
    } else {
      nodes.push(
        el("span", {
          class: "badge badge-neutral",
          title: "First odometer reading establishes a baseline for the next fill-up",
          text: "Baseline",
        })
      );
    }

    if (item.warnings && item.warnings.length > 0) {
      const tip = item.warnings.map(warningText).join(" ");
      nodes.push(
        el("span", { class: "warn-pill", title: tip, "aria-label": tip }, [icon("alert")])
      );
    }
    return el("span", { class: "eff-cell" }, nodes);
  };

  const makeActions = (item) =>
    el("span", { class: "row-actions" }, [
      el(
        "button",
        {
          type: "button",
          class: "icon-btn icon-btn-sm",
          title: "Edit fill-up",
          "aria-label": "Edit fill-up",
          onclick: () => openFillupDrawer(item),
        },
        [icon("edit")]
      ),
      el(
        "button",
        {
          type: "button",
          class: "icon-btn icon-btn-sm icon-btn-danger",
          title: "Delete fill-up",
          "aria-label": "Delete fill-up",
          onclick: () => confirmDeleteFillup(item),
        },
        [icon("trash")]
      ),
    ]);

  // Desktop table
  const tbody = el("tbody");
  for (const item of state.fillups) {
    const dateSub = [item.station, item.notes].filter(Boolean).join(" · ");
    tbody.appendChild(
      el("tr", {}, [
        el("td", {}, [
          el("span", { class: "cell-primary", text: fmtDate(item.fill_date) }),
          dateSub ? el("span", { class: "cell-sub", text: dateSub }) : null,
        ]),
        el("td", {
          class: "col-num",
          text: item.odometer !== null ? `${fmtNum(item.odometer, 0)} ${u.dist}` : "—",
        }),
        el("td", {
          class: "col-num",
          text: item.trip_distance !== null ? `${fmtNum(item.trip_distance, 1)} ${u.dist}` : "—",
        }),
        el("td", { class: "col-num", text: `${fmtNum(item.fuel_amount, 2)} ${u.vol}` }),
        el("td", { class: "col-num cell-primary", text: fmtMoney(item.total_cost) }),
        el("td", { class: "col-num", text: fmtMoney(item.price_per_unit, 3) }),
        el("td", { class: "col-num" }, [effCellContent(item)]),
        el("td", { class: "col-actions" }, [makeActions(item)]),
      ])
    );
  }

  const tableWrap = el("div", { class: "table-wrap" }, [
    el("table", { class: "data-table" }, [
      el("thead", {}, [
        el("tr", {}, [
          el("th", { text: "Date" }),
          el("th", { class: "col-num", text: `Odometer` }),
          el("th", { class: "col-num", text: `Trip` }),
          el("th", { class: "col-num", text: `Fuel (${u.vol})` }),
          el("th", { class: "col-num", text: "Total" }),
          el("th", { class: "col-num", text: u.pricePerVol }),
          el("th", { class: "col-num", text: u.eff }),
          el("th", { class: "col-actions", text: "" }),
        ]),
      ]),
      tbody,
    ]),
  ]);

  // Mobile cards
  const mobileWrap = el("div", { class: "mobile-cards" });
  for (const item of state.fillups) {
    mobileWrap.appendChild(
      el("div", { class: "entry-card" }, [
        el("div", { class: "entry-card-top" }, [
          el("div", {}, [
            el("div", { class: "cell-primary", text: fmtDate(item.fill_date) }),
            item.station ? el("div", { class: "cell-sub", text: item.station }) : null,
          ]),
          makeActions(item),
        ]),
        el("div", { class: "entry-card-grid" }, [
          el("div", {}, [
            el("div", { class: "entry-stat-label", text: "Efficiency" }),
            el("div", { class: "entry-stat-val" }, [effCellContent(item)]),
          ]),
          el("div", {}, [
            el("div", { class: "entry-stat-label", text: "Total" }),
            el("div", { class: "entry-stat-val", text: fmtMoney(item.total_cost) }),
          ]),
          el("div", {}, [
            el("div", { class: "entry-stat-label", text: "Fuel" }),
            el("div", { class: "entry-stat-val", text: `${fmtNum(item.fuel_amount, 2)} ${u.vol}` }),
          ]),
          el("div", {}, [
            el("div", { class: "entry-stat-label", text: "Odometer" }),
            el("div", {
              class: "entry-stat-val",
              text: item.odometer !== null ? fmtInt(item.odometer) : "—",
            }),
          ]),
          el("div", {}, [
            el("div", { class: "entry-stat-label", text: "Trip" }),
            el("div", {
              class: "entry-stat-val",
              text: item.trip_distance !== null ? `${fmtNum(item.trip_distance, 1)} ${u.dist}` : "—",
            }),
          ]),
          el("div", {}, [
            el("div", { class: "entry-stat-label", text: u.pricePerVol }),
            el("div", { class: "entry-stat-val", text: fmtMoney(item.price_per_unit, 3) }),
          ]),
        ]),
        item.notes ? el("div", { class: "cell-sub", text: item.notes }) : null,
      ])
    );
  }

  container.append(tableWrap, mobileWrap);
}

function renderMaintenance() {
  const container = $("maintenance-content");
  clear(container);
  const u = unitLabels(state.unitSystem);
  $("maintenance-count-badge").textContent = String(
    state.summary?.counts?.total_maintenance ?? state.maintenance.length
  );

  if (state.maintenance.length === 0) {
    const isFiltered = Boolean(state.maintenanceSearch.trim() || state.maintenanceCategory);
    container.appendChild(
      el("div", { class: "empty-state" }, [
        el("span", { class: "empty-state-icon" }, [icon("wrench")]),
        el("div", {
          class: "empty-state-title",
          text: isFiltered ? "No matching maintenance records" : "No maintenance logged yet",
        }),
        el("div", {
          class: "empty-state-text",
          text: isFiltered
            ? "Try adjusting your search or category filter."
            : "Keep a tidy service history with dates, shops, and work performed.",
        }),
        isFiltered
          ? null
          : el("button", {
              type: "button",
              class: "btn btn-secondary",
              text: "Log first service",
              onclick: () => openMaintenanceDrawer(),
            }),
      ])
    );
    return;
  }

  const list = el("div", { class: "maint-list" });
  for (const item of state.maintenance) {
    list.appendChild(
      el("article", { class: "maint-row" }, [
        el("div", { class: "maint-date", text: fmtDate(item.service_date) }),
        el("div", { class: "maint-main" }, [
          el("div", { class: "maint-title-line" }, [
            el("span", { class: "maint-location", text: item.location }),
            item.category
              ? el("span", { class: "badge badge-neutral", text: item.category })
              : null,
          ]),
          el("p", { class: "maint-summary", text: item.summary }),
        ]),
        el("div", { class: "maint-meta" }, [
          el("div", {}, [
            item.cost !== null && item.cost !== undefined
              ? el("div", { class: "maint-cost", text: fmtMoney(item.cost) })
              : null,
            item.odometer !== null && item.odometer !== undefined
              ? el("div", { class: "maint-odo", text: `${fmtNum(item.odometer, 0)} ${u.dist}` })
              : null,
          ]),
          el("span", { class: "row-actions" }, [
            el(
              "button",
              {
                type: "button",
                class: "icon-btn icon-btn-sm",
                title: "Edit service entry",
                "aria-label": "Edit service entry",
                onclick: () => openMaintenanceDrawer(item),
              },
              [icon("edit")]
            ),
            el(
              "button",
              {
                type: "button",
                class: "icon-btn icon-btn-sm icon-btn-danger",
                title: "Delete service entry",
                "aria-label": "Delete service entry",
                onclick: () => confirmDeleteMaintenance(item),
              },
              [icon("trash")]
            ),
          ]),
        ]),
      ])
    );
  }
  container.appendChild(list);
}

function renderVehicleManagerList() {
  const list = $("vehicle-manager-list");
  clear(list);
  const canDelete = state.vehicles.length > 1;

  for (const v of state.vehicles) {
    const desc = vehicleDescriptor(v);
    const metaParts = [];
    if (desc) metaParts.push(desc);
    metaParts.push(`${v.fillup_count} fill-ups`);
    metaParts.push(`${v.maintenance_count} service`);
    if (v.notes) metaParts.push(v.notes);

    list.appendChild(
      el(
        "div",
        { class: v.id === state.activeVehicleId ? "vehicle-item vehicle-item-active" : "vehicle-item" },
        [
          el("div", { class: "vehicle-item-info" }, [
            el("div", { class: "vehicle-item-name" }, [
              el("span", { text: v.name }),
              v.is_primary ? el("span", { class: "badge badge-accent", text: "Primary" }) : null,
            ]),
            el("div", { class: "vehicle-item-meta", text: metaParts.join(" · ") }),
          ]),
          el("div", { class: "vehicle-item-actions" }, [
            v.is_primary
              ? null
              : el(
                  "button",
                  {
                    type: "button",
                    class: "icon-btn icon-btn-sm",
                    title: "Set as primary vehicle",
                    "aria-label": `Set ${v.name} as primary`,
                    onclick: async () => {
                      try {
                        await api.setPrimaryVehicle(v.id);
                        showToast(`${v.name} is now your primary vehicle.`);
                        await loadVehicles();
                        renderVehicleManagerList();
                        renderVehicleHeaderAndDropdown();
                      } catch (err) {
                        showToast(err.message, true);
                      }
                    },
                  },
                  [icon("star")]
                ),
            el(
              "button",
              {
                type: "button",
                class: "icon-btn icon-btn-sm",
                title: "Edit vehicle",
                "aria-label": `Edit ${v.name}`,
                onclick: () => populateVehicleForm(v),
              },
              [icon("edit")]
            ),
            el(
              "button",
              {
                type: "button",
                class: "icon-btn icon-btn-sm icon-btn-danger",
                title: canDelete ? "Delete vehicle" : "Cannot delete the only vehicle",
                "aria-label": `Delete ${v.name}`,
                disabled: !canDelete,
                onclick: () => confirmDeleteVehicle(v),
              },
              [icon("trash")]
            ),
          ]),
        ]
      )
    );
  }
}

function populateVehicleForm(vehicle = null) {
  state.editingVehicleId = vehicle ? vehicle.id : null;
  $("vehicle-form-title").textContent = vehicle ? "Edit Vehicle" : "Add Vehicle";
  $("save-vehicle-btn").textContent = vehicle ? "Save Changes" : "Add Vehicle";
  $("reset-vehicle-form-btn").hidden = !vehicle;
  $("vehicle-form-error").hidden = true;

  $("veh-name").value = vehicle ? vehicle.name : "";
  $("veh-year").value = vehicle && vehicle.year ? String(vehicle.year) : "";
  $("veh-make").value = vehicle && vehicle.make ? vehicle.make : "";
  $("veh-model").value = vehicle && vehicle.model ? vehicle.model : "";
  $("veh-notes").value = vehicle && vehicle.notes ? vehicle.notes : "";
  $("veh-primary").checked = vehicle ? Boolean(vehicle.is_primary) : false;
  $("veh-name").focus();
}

/* Drawers & modals */
function closeVehicleDropdown() {
  $("vehicle-dropdown").hidden = true;
  $("vehicle-trigger").setAttribute("aria-expanded", "false");
}

function openDrawer(drawerId) {
  closeVehicleDropdown();
  if (state.openDrawerId && state.openDrawerId !== drawerId) {
    $(state.openDrawerId).hidden = true;
  }
  state.openDrawerId = drawerId;
  $("drawer-backdrop").hidden = false;
  $(drawerId).hidden = false;
}

function closeAllDrawers() {
  if (state.openDrawerId) {
    $(state.openDrawerId).hidden = true;
    state.openDrawerId = null;
  }
  $("confirm-modal").hidden = true;
  $("drawer-backdrop").hidden = true;
  if (state.confirmResolver) {
    state.confirmResolver(false);
    state.confirmResolver = null;
  }
}

function askConfirm({ title, message, confirmLabel = "Delete" }) {
  $("confirm-title").textContent = title;
  $("confirm-message").textContent = message;
  $("confirm-ok-btn").textContent = confirmLabel;
  $("drawer-backdrop").hidden = false;
  $("confirm-modal").hidden = false;
  $("confirm-ok-btn").focus();
  return new Promise((resolve) => {
    state.confirmResolver = resolve;
  });
}

function resolveConfirm(accepted) {
  $("confirm-modal").hidden = true;
  if (!state.openDrawerId) {
    $("drawer-backdrop").hidden = true;
  }
  if (state.confirmResolver) {
    const fn = state.confirmResolver;
    state.confirmResolver = null;
    fn(accepted);
  }
}

function updateFillupPreview() {
  const box = $("fillup-preview");
  const u = unitLabels(state.unitSystem);
  const odoVal = parseFloat($("fillup-odometer").value);
  const tripVal = parseFloat($("fillup-trip").value);
  const fuelVal = parseFloat($("fillup-fuel").value);
  const costVal = parseFloat($("fillup-cost").value);
  const isFull = $("fillup-full-tank").checked;

  const hasOdo = Number.isFinite(odoVal) && odoVal >= 0;
  const hasTrip = Number.isFinite(tripVal) && tripVal > 0;
  const hasFuel = Number.isFinite(fuelVal) && fuelVal > 0;
  const hasCost = Number.isFinite(costVal) && costVal >= 0;

  const selectedVehicleId = Number($("fillup-vehicle").value);
  const lastOdo =
    selectedVehicleId === state.activeVehicleId && !state.editingFillupId
      ? state.summary?.kpis?.last_odometer
      : null;

  if (!state.editingFillupId) {
    $("fillup-odometer-hint").textContent =
      lastOdo !== null && lastOdo !== undefined
        ? `Last reading: ${fmtNum(lastOdo, 0)} ${u.dist}`
        : "Optional if trip distance entered";
  }

  let derivedTrip = null;
  let warnMsg = null;
  if (hasTrip) {
    derivedTrip = tripVal;
    if (hasOdo && lastOdo !== null && lastOdo !== undefined) {
      const delta = odoVal - lastOdo;
      if (delta < 0) warnMsg = `Lower than last reading (${fmtNum(lastOdo, 0)} ${u.dist})`;
    }
  } else if (hasOdo && lastOdo !== null && lastOdo !== undefined) {
    const delta = odoVal - lastOdo;
    if (delta > 0) {
      derivedTrip = delta;
    } else if (delta < 0) {
      warnMsg = `Odometer is below last reading (${fmtNum(lastOdo, 0)} ${u.dist})`;
    }
  }

  const chips = [];
  if (derivedTrip !== null) chips.push(`${fmtNum(derivedTrip, 1)} ${u.dist}`);
  if (hasFuel && hasCost) chips.push(`${fmtMoney(costVal / fuelVal, 3)} / ${u.vol}`);
  if (derivedTrip !== null && hasFuel && isFull) {
    const eff =
      u.system === "metric"
        ? (fuelVal / derivedTrip) * 100
        : derivedTrip / fuelVal;
    chips.push(`${fmtNum(eff, u.system === "metric" ? 2 : 1)} ${u.eff}`);
  } else if (!isFull && hasFuel) {
    chips.push("Partial fill (deferred to next full tank)");
  }
  if (derivedTrip !== null && hasCost) {
    chips.push(`${fmtMoney(costVal / derivedTrip, 3)} / ${u.dist}`);
  }

  if (chips.length === 0 && !warnMsg) {
    box.hidden = true;
    return;
  }

  clear(box);
  box.className = warnMsg ? "preview-strip preview-strip-warn" : "preview-strip";
  if (warnMsg) {
    box.appendChild(el("span", { text: `Note: ${warnMsg}` }));
  } else {
    box.appendChild(el("span", { text: `Preview: ${chips.join("  ·  ")}` }));
  }
  box.hidden = false;
}

function openFillupDrawer(item = null) {
  populateVehicleSelects();
  setActiveUnitControls();
  const u = unitLabels(state.unitSystem);
  state.editingFillupId = item ? item.id : null;
  $("fillup-form-error").hidden = true;

  $("fillup-drawer-title").textContent = item ? "Edit Fill-Up" : "Log Fill-Up";
  $("save-fillup-btn").textContent = item ? "Save Changes" : "Save Fill-Up";
  $("fillup-drawer-subtitle").textContent = `Values entered in ${u.dist} and ${u.vol}`;

  const lastOdo = state.summary?.kpis?.last_odometer;
  $("fillup-odometer-hint").textContent =
    !item && lastOdo !== null && lastOdo !== undefined
      ? `Last reading: ${fmtNum(lastOdo, 0)} ${u.dist}`
      : "Optional if trip distance entered";

  $("fillup-vehicle").value = String(item ? item.vehicle_id : state.activeVehicleId);
  $("fillup-date").value = item ? item.fill_date : todayIso();
  $("fillup-odometer").value =
    item && item.odometer !== null && item.odometer !== undefined ? String(item.odometer) : "";
  $("fillup-trip").value =
    item && item.trip_distance_input !== null && item.trip_distance_input !== undefined
      ? String(item.trip_distance_input)
      : "";
  $("fillup-fuel").value = item ? String(item.fuel_amount) : "";
  $("fillup-cost").value = item ? String(item.total_cost) : "";
  $("fillup-full-tank").checked = item ? Boolean(item.is_full_tank) : true;
  $("fillup-station").value = item && item.station ? item.station : "";
  $("fillup-notes").value = item && item.notes ? item.notes : "";
  $("fillup-optional-details").open = Boolean(
    item && (!item.is_full_tank || item.station || item.notes)
  );

  updateFillupPreview();
  openDrawer("fillup-drawer");
  $("fillup-odometer").focus();
}

function openMaintenanceDrawer(item = null) {
  populateVehicleSelects();
  populateCategoryOptions();
  setActiveUnitControls();
  state.editingMaintenanceId = item ? item.id : null;
  $("maintenance-form-error").hidden = true;

  $("maintenance-drawer-title").textContent = item ? "Edit Maintenance" : "Log Maintenance";
  $("save-maintenance-btn").textContent = item ? "Save Changes" : "Save Service";

  $("maint-vehicle").value = String(item ? item.vehicle_id : state.activeVehicleId);
  $("maint-date").value = item ? item.service_date : todayIso();
  $("maint-location").value = item ? item.location : "";
  $("maint-summary").value = item ? item.summary : "";
  $("maint-category").value = item && item.category ? item.category : "";
  $("maint-odometer").value =
    item && item.odometer !== null && item.odometer !== undefined ? String(item.odometer) : "";
  $("maint-cost").value =
    item && item.cost !== null && item.cost !== undefined ? String(item.cost) : "";

  openDrawer("maintenance-drawer");
  $("maint-location").focus();
}

function openVehiclesDrawer() {
  populateVehicleForm(null);
  renderVehicleManagerList();
  openDrawer("vehicles-drawer");
}

/* Delete confirmations */
async function confirmDeleteFillup(item) {
  const ok = await askConfirm({
    title: "Delete fill-up?",
    message: `Remove the fill-up from ${fmtDate(item.fill_date)} (${fmtMoney(item.total_cost)})? MPG calculations will automatically recalculate.`,
  });
  if (!ok) return;
  try {
    await api.deleteFillup(item.id);
    showToast("Fill-up deleted.");
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function confirmDeleteMaintenance(item) {
  const ok = await askConfirm({
    title: "Delete maintenance entry?",
    message: `Remove "${item.location}" on ${fmtDate(item.service_date)}?`,
  });
  if (!ok) return;
  try {
    await api.deleteMaintenance(item.id);
    showToast("Maintenance record deleted.");
    await refreshAll();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function confirmDeleteVehicle(v) {
  const ok = await askConfirm({
    title: `Delete "${v.name}"?`,
    message: `This permanently removes ${v.fillup_count} fill-up(s) and ${v.maintenance_count} maintenance record(s) for this vehicle.`,
    confirmLabel: "Delete Vehicle",
  });
  if (!ok) return;
  try {
    const res = await api.deleteVehicle(v.id);
    showToast(`Deleted "${v.name}".`);
    if (state.activeVehicleId === v.id) {
      state.activeVehicleId = res.new_primary_id || null;
    }
    await loadVehicles();
    await refreshAll();
    renderVehicleManagerList();
  } catch (err) {
    showToast(err.message, true);
  }
}

/* Form handlers */
function parseOptionalNumber(raw) {
  const trimmed = String(raw || "").trim();
  if (!trimmed) return null;
  const num = Number(trimmed);
  return Number.isFinite(num) ? num : NaN;
}

async function handleFillupSubmit(ev) {
  ev.preventDefault();
  const errBox = $("fillup-form-error");
  errBox.hidden = true;

  const odometer = parseOptionalNumber($("fillup-odometer").value);
  const tripDistance = parseOptionalNumber($("fillup-trip").value);
  const fuelAmount = parseOptionalNumber($("fillup-fuel").value);
  const totalCost = parseOptionalNumber($("fillup-cost").value);

  if (Number.isNaN(odometer) || Number.isNaN(tripDistance)) {
    errBox.textContent = "Enter valid numeric mileage values.";
    errBox.hidden = false;
    return;
  }
  if (odometer === null && tripDistance === null) {
    errBox.textContent = "Enter overall odometer, trip distance, or both.";
    errBox.hidden = false;
    return;
  }
  if (fuelAmount === null || Number.isNaN(fuelAmount) || fuelAmount <= 0) {
    errBox.textContent = "Fuel amount must be greater than zero.";
    errBox.hidden = false;
    return;
  }
  if (totalCost === null || Number.isNaN(totalCost) || totalCost < 0) {
    errBox.textContent = "Total price must be zero or greater.";
    errBox.hidden = false;
    return;
  }

  const payload = {
    vehicle_id: Number($("fillup-vehicle").value),
    fill_date: $("fillup-date").value,
    odometer,
    trip_distance: tripDistance,
    fuel_amount: fuelAmount,
    total_cost: totalCost,
    is_full_tank: $("fillup-full-tank").checked,
    station: $("fillup-station").value.trim() || null,
    notes: $("fillup-notes").value.trim() || null,
    unit_system: state.unitSystem,
  };

  try {
    if (state.editingFillupId) {
      await api.updateFillup(state.editingFillupId, payload);
      showToast("Fill-up updated.");
    } else {
      await api.createFillup(payload);
      showToast("Fill-up saved.");
    }
    state.activeVehicleId = payload.vehicle_id;
    closeAllDrawers();
    await loadVehicles();
    await refreshAll();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.hidden = false;
  }
}

async function handleMaintenanceSubmit(ev) {
  ev.preventDefault();
  const errBox = $("maintenance-form-error");
  errBox.hidden = true;

  const location = $("maint-location").value.trim();
  const summary = $("maint-summary").value.trim();
  const odometer = parseOptionalNumber($("maint-odometer").value);
  const cost = parseOptionalNumber($("maint-cost").value);

  if (!location) {
    errBox.textContent = "Location or repair shop is required.";
    errBox.hidden = false;
    return;
  }
  if (!summary) {
    errBox.textContent = "Summary of maintenance performed is required.";
    errBox.hidden = false;
    return;
  }
  if (Number.isNaN(odometer) || (odometer !== null && odometer < 0)) {
    errBox.textContent = "Enter a valid odometer reading.";
    errBox.hidden = false;
    return;
  }
  if (Number.isNaN(cost) || (cost !== null && cost < 0)) {
    errBox.textContent = "Enter a valid cost.";
    errBox.hidden = false;
    return;
  }

  const payload = {
    vehicle_id: Number($("maint-vehicle").value),
    service_date: $("maint-date").value,
    location,
    summary,
    odometer,
    cost,
    category: $("maint-category").value || null,
    unit_system: state.unitSystem,
  };

  try {
    if (state.editingMaintenanceId) {
      await api.updateMaintenance(state.editingMaintenanceId, payload);
      showToast("Service record updated.");
    } else {
      await api.createMaintenance(payload);
      showToast("Service record saved.");
    }
    state.activeVehicleId = payload.vehicle_id;
    switchTab("maintenance");
    closeAllDrawers();
    await loadVehicles();
    await refreshAll();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.hidden = false;
  }
}

async function handleVehicleSubmit(ev) {
  ev.preventDefault();
  const errBox = $("vehicle-form-error");
  errBox.hidden = true;

  const name = $("veh-name").value.trim();
  if (!name) {
    errBox.textContent = "Display name is required.";
    errBox.hidden = false;
    return;
  }

  const rawYear = $("veh-year").value.trim();
  const year = rawYear ? Number(rawYear) : null;
  if (year !== null && (!Number.isInteger(year) || year < 1886 || year > 2100)) {
    errBox.textContent = "Year must be between 1886 and 2100.";
    errBox.hidden = false;
    return;
  }

  const payload = {
    name,
    year,
    make: $("veh-make").value.trim() || null,
    model: $("veh-model").value.trim() || null,
    notes: $("veh-notes").value.trim() || null,
    is_primary: $("veh-primary").checked,
  };

  try {
    if (state.editingVehicleId) {
      await api.updateVehicle(state.editingVehicleId, payload);
      showToast(`Updated "${name}".`);
    } else {
      const created = await api.createVehicle(payload);
      state.activeVehicleId = created.id;
      showToast(`Added "${name}".`);
    }
    populateVehicleForm(null);
    await loadVehicles();
    renderVehicleManagerList();
    await refreshAll();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.hidden = false;
  }
}

function switchTab(tab) {
  state.activeTab = tab;
  const isFuel = tab === "fillups";
  $("tab-fillups").classList.toggle("active", isFuel);
  $("tab-fillups").setAttribute("aria-selected", String(isFuel));
  $("tab-maintenance").classList.toggle("active", !isFuel);
  $("tab-maintenance").setAttribute("aria-selected", String(!isFuel));
  $("panel-fillups").hidden = !isFuel;
  $("panel-maintenance").hidden = isFuel;
  $("fillups-toolbar").hidden = !isFuel;
  $("maintenance-toolbar").hidden = isFuel;
}

/* Data loading */
async function loadVehicles() {
  const data = await api.listVehicles();
  state.vehicles = data.items || [];
  if (!state.vehicles.some((v) => v.id === state.activeVehicleId)) {
    const primary = state.vehicles.find((v) => v.is_primary) || state.vehicles[0];
    state.activeVehicleId = primary ? primary.id : null;
  }
  populateVehicleSelects();
}

async function refreshFillups() {
  if (!state.activeVehicleId) return;
  const res = await api.listFillups({
    vehicleId: state.activeVehicleId,
    units: state.unitSystem,
    sort: state.fillupSort,
    q: state.fillupSearch.trim(),
  });
  state.fillups = res.items || [];
  renderFillups();
}

async function refreshMaintenance() {
  if (!state.activeVehicleId) return;
  const res = await api.listMaintenance({
    vehicleId: state.activeVehicleId,
    units: state.unitSystem,
    category: state.maintenanceCategory,
    q: state.maintenanceSearch.trim(),
  });
  state.maintenance = res.items || [];
  renderMaintenance();
}

async function refreshAll() {
  if (!state.activeVehicleId) return;
  setActiveUnitControls();
  updateExportLinks();

  const [summaryData, fillData, maintData] = await Promise.all([
    api.getSummary({
      vehicleId: state.activeVehicleId,
      range: state.range,
      units: state.unitSystem,
    }),
    api.listFillups({
      vehicleId: state.activeVehicleId,
      units: state.unitSystem,
      sort: state.fillupSort,
      q: state.fillupSearch.trim(),
    }),
    api.listMaintenance({
      vehicleId: state.activeVehicleId,
      units: state.unitSystem,
      category: state.maintenanceCategory,
      q: state.maintenanceSearch.trim(),
    }),
  ]);

  state.summary = summaryData;
  state.fillups = fillData.items || [];
  state.maintenance = maintData.items || [];

  renderVehicleHeaderAndDropdown();
  renderKpis();
  renderCharts();
  renderFillups();
  renderMaintenance();
}

function debounce(fn, delayMs = 200) {
  let timer = null;
  return (...args) => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => fn(...args), delayMs);
  };
}

function bindEvents() {
  $("theme-toggle-btn").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
    applyTheme(cur === "dark" ? "light" : "dark");
  });

  $("vehicle-trigger").addEventListener("click", (ev) => {
    ev.stopPropagation();
    const menu = $("vehicle-dropdown");
    const open = !menu.hidden;
    menu.hidden = open;
    $("vehicle-trigger").setAttribute("aria-expanded", String(!open));
  });

  document.addEventListener("click", (ev) => {
    if (!$("vehicle-menu-wrap").contains(ev.target)) {
      closeVehicleDropdown();
    }
  });

  for (const btn of [$("unit-imperial-btn"), $("unit-metric-btn")]) {
    btn.addEventListener("click", async () => {
      const target = btn.dataset.unit;
      if (target === state.unitSystem) return;
      try {
        await api.setUnitSystem(target);
        state.unitSystem = target;
        await refreshAll();
        showToast(target === "metric" ? "Switched to metric (km · L · L/100km)." : "Switched to US units (mi · gal · MPG).");
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  document.querySelectorAll(".range-control .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".range-control .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.range = btn.dataset.range;
      refreshAll();
    });
  });

  $("chart-mode-price").addEventListener("click", () => {
    state.chartMode = "price";
    renderCharts();
  });
  $("chart-mode-monthly").addEventListener("click", () => {
    state.chartMode = "monthly";
    renderCharts();
  });

  $("tab-fillups").addEventListener("click", () => switchTab("fillups"));
  $("tab-maintenance").addEventListener("click", () => switchTab("maintenance"));

  $("fillups-sort").addEventListener("change", (ev) => {
    state.fillupSort = ev.target.value;
    refreshFillups();
  });
  $("fillups-search").addEventListener(
    "input",
    debounce((ev) => {
      state.fillupSearch = ev.target.value;
      refreshFillups();
    })
  );

  $("maintenance-category-filter").addEventListener("change", (ev) => {
    state.maintenanceCategory = ev.target.value;
    refreshMaintenance();
  });
  $("maintenance-search").addEventListener(
    "input",
    debounce((ev) => {
      state.maintenanceSearch = ev.target.value;
      refreshMaintenance();
    })
  );

  $("add-fillup-btn").addEventListener("click", () => openFillupDrawer());
  $("add-maintenance-btn").addEventListener("click", () => openMaintenanceDrawer());

  $("close-fillup-drawer").addEventListener("click", closeAllDrawers);
  $("cancel-fillup-btn").addEventListener("click", closeAllDrawers);
  $("close-maintenance-drawer").addEventListener("click", closeAllDrawers);
  $("cancel-maintenance-btn").addEventListener("click", closeAllDrawers);
  $("close-vehicles-drawer").addEventListener("click", closeAllDrawers);
  $("drawer-backdrop").addEventListener("click", closeAllDrawers);

  $("confirm-cancel-btn").addEventListener("click", () => resolveConfirm(false));
  $("confirm-ok-btn").addEventListener("click", () => resolveConfirm(true));

  $("fillup-form").addEventListener("submit", handleFillupSubmit);
  $("maintenance-form").addEventListener("submit", handleMaintenanceSubmit);
  $("vehicle-form").addEventListener("submit", handleVehicleSubmit);
  $("reset-vehicle-form-btn").addEventListener("click", () => populateVehicleForm(null));

  for (const id of [
    "fillup-vehicle",
    "fillup-odometer",
    "fillup-trip",
    "fillup-fuel",
    "fillup-cost",
    "fillup-full-tank",
  ]) {
    $(id).addEventListener("input", updateFillupPreview);
    $(id).addEventListener("change", updateFillupPreview);
  }

  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      if (!$("confirm-modal").hidden) {
        resolveConfirm(false);
      } else if (state.openDrawerId) {
        closeAllDrawers();
      } else {
        closeVehicleDropdown();
      }
    }
  });

  if (typeof ResizeObserver !== "undefined") {
    let resizeFrame = null;
    const ro = new ResizeObserver(() => {
      if (!state.summary) return;
      if (resizeFrame) cancelAnimationFrame(resizeFrame);
      resizeFrame = requestAnimationFrame(() => renderCharts());
    });
    ro.observe($("efficiency-chart"));
    ro.observe($("secondary-chart"));
  }
}

async function bootstrap() {
  initTheme();
  initStaticIcons();
  bindEvents();

  try {
    const settings = await api.getSettings();
    state.unitSystem = settings.unit_system || "imperial";
    state.categories = settings.maintenance_categories || [];
    populateCategoryOptions();
    await loadVehicles();
    await refreshAll();
  } catch (err) {
    showToast(`Failed to load data: ${err.message}`, true);
  }
}

bootstrap();
