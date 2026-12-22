import React, { useMemo, useState } from "react";

/**
 * Pure responsive SVG chart for Demand Forecasting & Historical Telemetry.
 * Renders:
 *  - P50 / actual load line
 *  - P10-P90 uncertainty band (when available)
 *  - Rated capacity horizontal line + 70% MEDIUM & 90% HIGH mock bands
 *  - Interactive hover tooltip
 */
export function ForecastChart({
  title,
  subtitle,
  points = [],
  ratedCapacityKva = null,
  unit = "kVA",
  mode = "forecast",
  height = 270,
}) {
  const [hoverIdx, setHoverIdx] = useState(null);

  const normalized = useMemo(() => {
    return points
      .map((p, idx) => {
        const yVal =
          p.p50_kva ??
          p.predicted_load_kva ??
          p.predicted_peak_kva ??
          p.load_kva ??
          p.peak_kva ??
          p.value ??
          null;
        const p10 = p.p10_kva ?? p.lower_bound_kva ?? p.lower_kva ?? yVal;
        const p90 = p.p90_kva ?? p.upper_bound_kva ?? p.upper_kva ?? yVal;
        const label =
          p.timestamp_ist ||
          p.timestamp ||
          p.forecast_for_ist ||
          p.date ||
          p.reading_date ||
          `#${idx + 1}`;
        return { idx, label, yVal: Number(yVal), p10: Number(p10), p90: Number(p90), raw: p };
      })
      .filter((d) => Number.isFinite(d.yVal));
  }, [points]);

  if (!normalized.length) {
    return (
      <div
        style={{
          padding: "28px",
          textAlign: "center",
          color: "#64748b",
          border: "1px dashed #cbd5e1",
          borderRadius: "12px",
          background: "#f8fafc",
        }}
      >
        No time-series points available for this selection.
      </div>
    );
  }

  const width = 820;
  const padL = 56;
  const padR = 24;
  const padT = 22;
  const padB = 42;
  const innerW = width - padL - padR;
  const innerH = height - padT - padB;

  const dataMax = Math.max(
    ...normalized.map((d) => Math.max(d.yVal, Number.isFinite(d.p90) ? d.p90 : d.yVal)),
    ratedCapacityKva ? Number(ratedCapacityKva) * 1.05 : 0
  );
  const yMax = Math.max(dataMax * 1.08, 10);
  const yMin = 0;

  const xOf = (i) =>
    normalized.length === 1 ? padL + innerW / 2 : padL + (i / (normalized.length - 1)) * innerW;
  const yOf = (v) => padT + innerH - ((v - yMin) / (yMax - yMin)) * innerH;

  const linePath = normalized
    .map((d, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(d.yVal).toFixed(1)}`)
    .join(" ");

  const hasBand =
    mode === "forecast" && normalized.some((d) => Number.isFinite(d.p10) && Number.isFinite(d.p90) && d.p90 > d.p10);

  const bandPath = hasBand
    ? [
        ...normalized.map((d, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(d.p90).toFixed(1)}`),
        ...[...normalized]
          .reverse()
          .map((d, i) => {
            const origIdx = normalized.length - 1 - i;
            return `L${xOf(origIdx).toFixed(1)},${yOf(d.p10).toFixed(1)}`;
          }),
        "Z",
      ].join(" ")
    : "";

  const ticks = 4;
  const yTicks = Array.from({ length: ticks + 1 }, (_, i) => (yMax / ticks) * i);
  const xStep = Math.max(1, Math.floor(normalized.length / 6));

  const active = hoverIdx !== null ? normalized[hoverIdx] : null;
  const strokeColor = mode === "forecast" ? "#0284c7" : "#0d9488";
  const bandFill = "rgba(13, 148, 136, 0.16)";

  const shortLabel = (str) => {
    const s = String(str);
    if (s.includes("T")) return s.slice(5, 16).replace("T", " ");
    return s.slice(0, 10);
  };

  return (
    <div
      style={{
        background: "#fff",
        border: "1px solid #e2e8f0",
        borderRadius: "14px",
        padding: "16px",
        position: "relative",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, marginBottom: 8, flexWrap: "wrap" }}>
        <div>
          <div style={{ fontWeight: 800, color: "#0f172a", fontSize: "0.98rem" }}>{title}</div>
          {subtitle && <div style={{ color: "#64748b", fontSize: "0.8rem" }}>{subtitle}</div>}
        </div>
        <div style={{ display: "flex", gap: 12, fontSize: "0.75rem", color: "#475569", flexWrap: "wrap" }}>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            <span style={{ width: 12, height: 3, background: strokeColor, display: "inline-block" }} />
            {mode === "forecast" ? "Predicted (P50)" : "Observed"}
          </span>
          {hasBand && (
            <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
              <span style={{ width: 12, height: 10, background: "rgba(0,102,230,0.16)", display: "inline-block", borderRadius: 2 }} />
              P10–P90 Band
            </span>
          )}
          {ratedCapacityKva && (
            <>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                <span style={{ width: 12, height: 2, borderTop: "2px dashed #dc2626", display: "inline-block" }} />
                90% HIGH ({(ratedCapacityKva * 0.9).toFixed(1)})
              </span>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                <span style={{ width: 12, height: 2, borderTop: "2px dashed #d97706", display: "inline-block" }} />
                70% MED ({(ratedCapacityKva * 0.7).toFixed(1)})
              </span>
            </>
          )}
        </div>
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: "100%", height: "auto", display: "block" }}
        onMouseLeave={() => setHoverIdx(null)}
      >
        {/* Y gridlines */}
        {yTicks.map((tv) => (
          <g key={tv}>
            <line
              x1={padL}
              x2={width - padR}
              y1={yOf(tv)}
              y2={yOf(tv)}
              stroke="#e2e8f0"
              strokeWidth="1"
            />
            <text
              x={padL - 8}
              y={yOf(tv) + 4}
              fontSize="11"
              fill="#64748b"
              textAnchor="end"
            >
              {tv.toFixed(tv >= 100 ? 0 : 1)}
            </text>
          </g>
        ))}

        {/* Mock threshold bands (70% MEDIUM, 90% HIGH, 100% Rated) */}
        {ratedCapacityKva && (
          <>
            <line
              x1={padL}
              x2={width - padR}
              y1={yOf(ratedCapacityKva * 0.7)}
              y2={yOf(ratedCapacityKva * 0.7)}
              stroke="#d97706"
              strokeDasharray="5 4"
              strokeWidth="1.4"
            />
            <line
              x1={padL}
              x2={width - padR}
              y1={yOf(ratedCapacityKva * 0.9)}
              y2={yOf(ratedCapacityKva * 0.9)}
              stroke="#dc2626"
              strokeDasharray="5 4"
              strokeWidth="1.4"
            />
            <line
              x1={padL}
              x2={width - padR}
              y1={yOf(ratedCapacityKva)}
              y2={yOf(ratedCapacityKva)}
              stroke="#0f172a"
              strokeWidth="1.2"
              opacity="0.65"
            />
            <text x={width - padR - 4} y={yOf(ratedCapacityKva) - 4} fontSize="10" fill="#0f172a" textAnchor="end">
              Rated {ratedCapacityKva} {unit}
            </text>
          </>
        )}

        {/* Uncertainty band */}
        {hasBand && <path d={bandPath} fill={bandFill} />}

        {/* Main line */}
        <path d={linePath} fill="none" stroke={strokeColor} strokeWidth="2.4" strokeLinejoin="round" />

        {/* X axis labels */}
        {normalized.map((d, i) => {
          if (i % xStep !== 0 && i !== normalized.length - 1) return null;
          return (
            <text
              key={d.idx}
              x={xOf(i)}
              y={height - 12}
              fontSize="10"
              fill="#64748b"
              textAnchor="middle"
            >
              {shortLabel(d.label)}
            </text>
          );
        })}

        {/* Hover targets */}
        {normalized.map((d, i) => (
          <circle
            key={`pt-${d.idx}`}
            cx={xOf(i)}
            cy={yOf(d.yVal)}
            r={hoverIdx === i ? 5 : 3}
            fill={hoverIdx === i ? strokeColor : "transparent"}
            stroke={hoverIdx === i ? "#fff" : "transparent"}
            strokeWidth="2"
            style={{ cursor: "pointer" }}
            onMouseEnter={() => setHoverIdx(i)}
          />
        ))}
        {/* Wider invisible hit strips for smooth hovering */}
        {normalized.map((d, i) => (
          <rect
            key={`hit-${d.idx}`}
            x={xOf(i) - Math.max(4, innerW / normalized.length / 2)}
            y={padT}
            width={Math.max(8, innerW / normalized.length)}
            height={innerH}
            fill="transparent"
            onMouseEnter={() => setHoverIdx(i)}
          />
        ))}
      </svg>

      {active && (
        <div
          style={{
            marginTop: 6,
            padding: "6px 10px",
            background: "#f1f5f9",
            borderRadius: 8,
            fontSize: "0.78rem",
            color: "#0f172a",
            display: "flex",
            gap: 14,
            flexWrap: "wrap",
          }}
        >
          <strong>{shortLabel(active.label)}</strong>
          <span>
            {mode === "forecast" ? "P50" : "Load"}: <strong>{active.yVal.toFixed(2)} {unit}</strong>
          </span>
          {hasBand && (
            <span>
              Range: {active.p10.toFixed(2)} – {active.p90.toFixed(2)} {unit}
            </span>
          )}
          {ratedCapacityKva && (
            <span>
              Util: <strong>{((active.yVal / ratedCapacityKva) * 100).toFixed(1)}%</strong>
            </span>
          )}
        </div>
      )}
    </div>
  );
}
