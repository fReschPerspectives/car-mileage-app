/**
 * Zero-dependency interactive SVG charts (strict-CSP compatible: no inline styles or innerHTML).
 * Supports smooth monotone cubic line+area charts and stacked monthly spend bar charts.
 */

import { clear, el, icon, svgEl } from "./dom.js";
import { fmtMoney, fmtMonth, fmtNum, fmtShortDate } from "./units.js";

function niceBounds(values, { floorZero = false, padRatio = 0.14 } = {}) {
  let min = Math.min(...values);
  let max = Math.max(...values);
  if (min === max) {
    const pad = min === 0 ? 1 : Math.abs(min) * 0.15;
    min = floorZero ? 0 : min - pad;
    max = max + pad;
  } else {
    const span = max - min;
    min = floorZero ? 0 : Math.max(0, min - span * padRatio);
    max = max + span * padRatio;
  }
  const rawStep = (max - min) / 4;
  const mag = Math.pow(10, Math.floor(Math.log10(rawStep || 1)));
  const norm = rawStep / mag;
  let step = mag;
  if (norm > 5) step = 10 * mag;
  else if (norm > 2) step = 5 * mag;
  else if (norm > 1) step = 2 * mag;

  const niceMin = floorZero ? 0 : Math.floor(min / step) * step;
  const niceMax = Math.ceil(max / step) * step;
  const ticks = [];
  for (let v = niceMin; v <= niceMax + step * 0.001; v += step) {
    ticks.push(Number(v.toFixed(4)));
  }
  return { min: niceMin, max: niceMax, ticks };
}

/** Fritsch-Carlson monotone cubic spline path so curves stay smooth without overshoot. */
function monotonePath(points) {
  if (points.length === 0) return "";
  if (points.length === 1) return `M ${points[0].x} ${points[0].y}`;
  if (points.length === 2) {
    return `M ${points[0].x.toFixed(2)} ${points[0].y.toFixed(2)} L ${points[1].x.toFixed(2)} ${points[1].y.toFixed(2)}`;
  }

  const n = points.length;
  const dxs = [];
  const dys = [];
  const ms = [];
  for (let i = 0; i < n - 1; i++) {
    const dx = points[i + 1].x - points[i].x;
    const dy = points[i + 1].y - points[i].y;
    dxs.push(dx);
    dys.push(dy);
    ms.push(dx === 0 ? 0 : dy / dx);
  }

  const tangents = [ms[0]];
  for (let i = 1; i < n - 1; i++) {
    if (ms[i - 1] * ms[i] <= 0) {
      tangents.push(0);
    } else {
      tangents.push((ms[i - 1] + ms[i]) / 2);
    }
  }
  tangents.push(ms[n - 2]);

  for (let i = 0; i < n - 1; i++) {
    if (Math.abs(ms[i]) < 1e-9) {
      tangents[i] = 0;
      tangents[i + 1] = 0;
    } else {
      const a = tangents[i] / ms[i];
      const b = tangents[i + 1] / ms[i];
      const h = Math.hypot(a, b);
      if (h > 3) {
        const t = 3 / h;
        tangents[i] = t * a * ms[i];
        tangents[i + 1] = t * b * ms[i];
      }
    }
  }

  let d = `M ${points[0].x.toFixed(2)} ${points[0].y.toFixed(2)}`;
  for (let i = 0; i < n - 1; i++) {
    const p0 = points[i];
    const p1 = points[i + 1];
    const dx = dxs[i] / 3;
    const cp1x = p0.x + dx;
    const cp1y = p0.y + tangents[i] * dx;
    const cp2x = p1.x - dx;
    const cp2y = p1.y - tangents[i + 1] * dx;
    d += ` C ${cp1x.toFixed(2)} ${cp1y.toFixed(2)}, ${cp2x.toFixed(2)} ${cp2y.toFixed(2)}, ${p1.x.toFixed(2)} ${p1.y.toFixed(2)}`;
  }
  return d;
}

function renderEmpty(container, title, subtitle) {
  clear(container);
  container.appendChild(
    el("div", { class: "chart-empty" }, [
      icon("chart"),
      el("div", { class: "chart-empty-title", text: title }),
      el("div", { class: "chart-empty-sub", text: subtitle }),
    ])
  );
}

function truncateLabel(text, maxLen = 32) {
  const str = String(text || "");
  if (str.length <= maxLen) return str;
  return str.slice(0, maxLen - 1) + "…";
}

function createTooltipGroup() {
  const bg = svgEl("rect", {
    class: "chart-tooltip-bg",
    x: 0,
    y: 0,
    width: 176,
    height: 60,
    rx: 8,
  });
  const titleText = svgEl("text", { class: "chart-tooltip-title", x: 10, y: 18 });
  const line1 = svgEl("text", { class: "chart-tooltip-line", x: 10, y: 34 });
  const line2 = svgEl("text", { class: "chart-tooltip-line", x: 10, y: 49 });
  const group = svgEl("g", { hidden: true, "pointer-events": "none" }, [
    bg,
    titleText,
    line1,
    line2,
  ]);

  return {
    group,
    show({ anchorX, anchorY, chartWidth, padTop, plotHeight, title, rows }) {
      const safeTitle = truncateLabel(title, 34);
      const safeRows = rows.map((r) => truncateLabel(r, 38));
      const longest = Math.max(safeTitle.length, ...safeRows.map((r) => r.length));
      const boxW = Math.max(156, Math.min(248, longest * 6.5 + 22));
      const boxH = 26 + safeRows.length * 15;
      bg.setAttribute("width", String(boxW));
      bg.setAttribute("height", String(boxH));
      titleText.textContent = safeTitle;
      line1.textContent = safeRows[0] || "";
      line2.textContent = safeRows[1] || "";

      const placeRight = anchorX + boxW + 18 <= chartWidth - 6;
      const tx = placeRight ? anchorX + 12 : Math.max(6, anchorX - boxW - 12);
      const ty = Math.min(
        Math.max(padTop, anchorY - boxH / 2),
        padTop + plotHeight - boxH
      );
      group.setAttribute("transform", `translate(${tx.toFixed(1)}, ${ty.toFixed(1)})`);
      group.removeAttribute("hidden");
    },
    hide() {
      group.setAttribute("hidden", "");
    },
  };
}

let gradientSeq = 0;

export function renderLineChart(container, config) {
  const {
    series,
    variant = "primary",
    avgValue = null,
    avgLabel = null,
    formatY = (v) => fmtNum(v, 1),
    tooltipFor,
    emptyTitle,
    emptySubtitle,
    floorZero = false,
  } = config;

  if (!series || series.length === 0) {
    renderEmpty(container, emptyTitle, emptySubtitle);
    return;
  }

  const width = Math.max(300, Math.round(container.clientWidth || 520));
  const height = 230;
  const padLeft = 48;
  const padRight = 18;
  const padTop = 18;
  const padBottom = 32;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const vals = series.map((d) => Number(d.value));
  if (avgValue !== null && Number.isFinite(avgValue)) {
    vals.push(avgValue);
  }
  const { min, max, ticks } = niceBounds(vals, { floorZero });
  const rangeY = max - min || 1;

  const xAt = (idx) =>
    series.length === 1
      ? padLeft + plotW / 2
      : padLeft + (idx / (series.length - 1)) * plotW;
  const yAt = (val) => padTop + plotH - ((val - min) / rangeY) * plotH;

  const gradId = `area-grad-${++gradientSeq}`;
  const strokeVar = variant === "secondary" ? "var(--secondary-series)" : "var(--accent)";

  const defs = svgEl("defs", {}, [
    svgEl("linearGradient", { id: gradId, x1: "0", y1: "0", x2: "0", y2: "1" }, [
      svgEl("stop", { offset: "0%", "stop-color": strokeVar, "stop-opacity": "0.22" }),
      svgEl("stop", { offset: "100%", "stop-color": strokeVar, "stop-opacity": "0.01" }),
    ]),
  ]);

  const svg = svgEl("svg", {
    class: "chart-svg",
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": emptyTitle || "Time series chart",
  }, [defs]);

  // Horizontal grid + Y labels
  for (const t of ticks) {
    const y = yAt(t);
    svg.appendChild(
      svgEl("line", {
        class: "chart-grid-line",
        x1: padLeft,
        y1: y.toFixed(1),
        x2: width - padRight,
        y2: y.toFixed(1),
      })
    );
    svg.appendChild(
      svgEl("text", {
        class: "chart-axis-text",
        x: padLeft - 8,
        y: (y + 4).toFixed(1),
        "text-anchor": "end",
        text: formatY(t),
      })
    );
  }

  // Average reference line
  if (avgValue !== null && Number.isFinite(avgValue)) {
    const ay = yAt(avgValue);
    svg.appendChild(
      svgEl("line", {
        class: "chart-avg-line",
        x1: padLeft,
        y1: ay.toFixed(1),
        x2: width - padRight,
        y2: ay.toFixed(1),
      })
    );
    if (avgLabel) {
      svg.appendChild(
        svgEl("text", {
          class: "chart-avg-label",
          x: width - padRight - 2,
          y: Math.max(padTop + 10, ay - 5).toFixed(1),
          "text-anchor": "end",
          text: avgLabel,
        })
      );
    }
  }

  const pts = series.map((d, i) => ({
    x: xAt(i),
    y: yAt(Number(d.value)),
    data: d,
  }));

  if (pts.length >= 2) {
    const lineD = monotonePath(pts);
    const baselineY = padTop + plotH;
    const areaD = `${lineD} L ${pts[pts.length - 1].x.toFixed(2)} ${baselineY.toFixed(2)} L ${pts[0].x.toFixed(2)} ${baselineY.toFixed(2)} Z`;

    svg.appendChild(svgEl("path", { d: areaD, fill: `url(#${gradId})` }));
    svg.appendChild(
      svgEl("path", {
        d: lineD,
        class: variant === "secondary" ? "chart-line-secondary" : "chart-line-primary",
      })
    );
  }

  // X-axis date ticks
  const maxLabels = Math.max(2, Math.floor(plotW / 86));
  const stepIdx = Math.max(1, Math.ceil((pts.length - 1) / (maxLabels - 1)));
  for (let i = 0; i < pts.length; i++) {
    if (i === 0 || i === pts.length - 1 || i % stepIdx === 0) {
      if (i !== pts.length - 1 && pts.length > 2 && pts[pts.length - 1].x - pts[i].x < 56) {
        continue;
      }
      svg.appendChild(
        svgEl("text", {
          class: "chart-axis-text",
          x: pts[i].x.toFixed(1),
          y: height - 9,
          "text-anchor": i === 0 ? "start" : i === pts.length - 1 ? "end" : "middle",
          text: fmtShortDate(pts[i].data.date),
        })
      );
    }
  }

  const crosshair = svgEl("line", {
    class: "chart-crosshair",
    y1: padTop,
    y2: padTop + plotH,
    hidden: true,
  });
  svg.appendChild(crosshair);

  const dots = [];
  const tooltip = createTooltipGroup();

  const activate = (idx) => {
    const p = pts[idx];
    crosshair.setAttribute("x1", p.x.toFixed(1));
    crosshair.setAttribute("x2", p.x.toFixed(1));
    crosshair.removeAttribute("hidden");
    dots.forEach((dot, dIdx) => {
      dot.setAttribute("r", dIdx === idx ? "5.5" : pts.length > 24 ? "2.6" : "3.6");
      dot.classList.toggle("chart-dot-active", dIdx === idx);
    });
    const info = tooltipFor(p.data);
    tooltip.show({
      anchorX: p.x,
      anchorY: p.y,
      chartWidth: width,
      padTop,
      plotHeight: plotH,
      title: info.title,
      rows: info.rows,
    });
  };

  const deactivate = () => {
    crosshair.setAttribute("hidden", "");
    tooltip.hide();
    dots.forEach((dot) => {
      dot.setAttribute("r", pts.length > 24 ? "2.6" : "3.6");
      dot.classList.remove("chart-dot-active");
    });
  };

  pts.forEach((p, idx) => {
    const dot = svgEl("circle", {
      class: variant === "secondary" ? "chart-dot-secondary" : "chart-dot-primary",
      cx: p.x.toFixed(1),
      cy: p.y.toFixed(1),
      r: pts.length > 24 ? "2.6" : "3.6",
      tabindex: "0",
      role: "button",
      "aria-label": `${p.data.date}: ${tooltipFor(p.data).title}`,
    });
    dot.addEventListener("focus", () => activate(idx));
    dot.addEventListener("blur", deactivate);
    svg.appendChild(dot);
    dots.push(dot);

    const prevX = idx === 0 ? padLeft : (pts[idx - 1].x + p.x) / 2;
    const nextX = idx === pts.length - 1 ? width - padRight : (p.x + pts[idx + 1].x) / 2;
    const hit = svgEl("rect", {
      class: "chart-hit",
      x: prevX.toFixed(1),
      y: padTop,
      width: Math.max(8, nextX - prevX).toFixed(1),
      height: plotH,
    });
    hit.addEventListener("mouseenter", () => activate(idx));
    hit.addEventListener("mousemove", () => activate(idx));
    svg.appendChild(hit);
  });

  svg.addEventListener("mouseleave", deactivate);
  svg.appendChild(tooltip.group);

  clear(container);
  container.appendChild(svg);
}

export function renderMonthlySpendChart(container, monthly, distUnit) {
  if (!monthly || monthly.length === 0) {
    renderEmpty(
      container,
      "No monthly spending yet",
      "Log a fill-up or maintenance visit to see spending by month."
    );
    return;
  }

  const width = Math.max(300, Math.round(container.clientWidth || 440));
  const height = 210;
  const padLeft = 52;
  const padRight = 14;
  const padTop = 14;
  const padBottom = 30;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const totals = monthly.map((m) => Number(m.total_spend || 0));
  const { max, ticks } = niceBounds(totals.length ? totals : [0], { floorZero: true });
  const rangeY = max || 1;
  const yAt = (val) => padTop + plotH - (val / rangeY) * plotH;

  const svg = svgEl("svg", {
    class: "chart-svg chart-svg-monthly",
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": "Monthly fuel and maintenance spend",
  });

  for (const t of ticks) {
    const y = yAt(t);
    svg.appendChild(
      svgEl("line", {
        class: "chart-grid-line",
        x1: padLeft,
        y1: y.toFixed(1),
        x2: width - padRight,
        y2: y.toFixed(1),
      })
    );
    svg.appendChild(
      svgEl("text", {
        class: "chart-axis-text",
        x: padLeft - 8,
        y: (y + 4).toFixed(1),
        "text-anchor": "end",
        text: "$" + Math.round(t).toLocaleString(),
      })
    );
  }

  const slotW = plotW / monthly.length;
  const barW = Math.min(36, Math.max(10, slotW * 0.56));
  const tooltip = createTooltipGroup();

  const labelStep = Math.max(1, Math.ceil(monthly.length / 6));

  monthly.forEach((m, idx) => {
    const cx = padLeft + slotW * idx + slotW / 2;
    const x = cx - barW / 2;
    const fuel = Number(m.fuel_spend || 0);
    const maint = Number(m.maintenance_spend || 0);
    const baseY = padTop + plotH;

    const fuelH = (fuel / rangeY) * plotH;
    const maintH = (maint / rangeY) * plotH;

    if (fuelH > 0) {
      svg.appendChild(
        svgEl("rect", {
          class: "chart-bar-fuel",
          x: x.toFixed(1),
          y: (baseY - fuelH).toFixed(1),
          width: barW.toFixed(1),
          height: Math.max(1, fuelH).toFixed(1),
          rx: maintH > 0 ? 0 : 4,
        })
      );
    }

    if (maintH > 0) {
      svg.appendChild(
        svgEl("rect", {
          class: "chart-bar-maint",
          x: x.toFixed(1),
          y: (baseY - fuelH - maintH).toFixed(1),
          width: barW.toFixed(1),
          height: Math.max(1, maintH).toFixed(1),
          rx: 4,
        })
      );
    }

    if (idx === 0 || idx === monthly.length - 1 || idx % labelStep === 0) {
      svg.appendChild(
        svgEl("text", {
          class: "chart-axis-text",
          x: cx.toFixed(1),
          y: height - 8,
          "text-anchor": "middle",
          text: fmtMonth(m.month),
        })
      );
    }

    const hit = svgEl("rect", {
      class: "chart-hit",
      x: (padLeft + slotW * idx).toFixed(1),
      y: padTop,
      width: slotW.toFixed(1),
      height: plotH,
    });
    const show = () => {
      const distStr = m.distance > 0 ? ` · ${fmtNum(m.distance, 0)} ${distUnit}` : "";
      tooltip.show({
        anchorX: cx,
        anchorY: yAt(fuel + maint),
        chartWidth: width,
        padTop,
        plotHeight: plotH,
        title: `${fmtMonth(m.month)} — ${fmtMoney(fuel + maint)}`,
        rows: [
          `Fuel: ${fmtMoney(fuel)} (${m.fill_count} fills)`,
          `Service: ${fmtMoney(maint)}${distStr}`,
        ],
      });
    };
    hit.addEventListener("mouseenter", show);
    hit.addEventListener("mousemove", show);
    svg.appendChild(hit);
  });

  svg.addEventListener("mouseleave", () => tooltip.hide());
  svg.appendChild(tooltip.group);

  const legend = el("div", { class: "chart-legend" }, [
    el("span", { class: "legend-item" }, [
      el("span", { class: "legend-swatch swatch-fuel" }),
      "Fuel",
    ]),
    el("span", { class: "legend-item" }, [
      el("span", { class: "legend-swatch swatch-maint" }),
      "Maintenance",
    ]),
  ]);

  clear(container);
  container.appendChild(svg);
  container.appendChild(legend);
}
