import React from 'react';
import { BarChart3, ScatterChart as ScatterIcon, LineChart as LineIcon } from 'lucide-react';
import type { VisualizationSpec } from '../api/types';

interface DiscoveryChartProps {
  spec?: VisualizationSpec | null;
}

export const DiscoveryChart: React.FC<DiscoveryChartProps> = ({ spec }) => {
  if (!spec || !spec.data || !Array.isArray(spec.data) || spec.data.length === 0) {
    return null;
  }

  const { chart_type, title, x_label, y_label, x_key, y_key, data } = spec;

  const width = 560;
  const height = 220;
  const padLeft = 60;
  const padRight = 28;
  const padTop = 24;
  const padBottom = 46;
  const plotWidth = width - padLeft - padRight;
  const plotHeight = height - padTop - padBottom;

  const formatTick = (val: number): string => {
    const abs = Math.abs(val);
    if (abs >= 1_000_000) return `${(val / 1_000_000).toFixed(1)}M`;
    if (abs >= 10_000) return `${(val / 1_000).toFixed(1)}k`;
    if (abs >= 100) return String(Math.round(val));
    return val.toFixed(1);
  };

  const getChartIcon = () => {
    switch (chart_type) {
      case 'scatter':
        return <ScatterIcon className="h-3.5 w-3.5 text-[#0f766e]" />;
      case 'line':
        return <LineIcon className="h-3.5 w-3.5 text-[#0b5fff]" />;
      default:
        return <BarChart3 className="h-3.5 w-3.5 text-[#0b5fff]" />;
    }
  };

  const renderScatter = () => {
    const validPoints = data
      .map((d) => ({ x: Number(d[x_key]), y: Number(d[y_key]) }))
      .filter((d) => !isNaN(d.x) && !isNaN(d.y));

    if (validPoints.length === 0) return null;

    let minX = Math.min(...validPoints.map((d) => d.x));
    let maxX = Math.max(...validPoints.map((d) => d.x));
    let minY = Math.min(...validPoints.map((d) => d.y));
    let maxY = Math.max(...validPoints.map((d) => d.y));

    if (minX === maxX) { minX -= 1; maxX += 1; }
    if (minY === maxY) { minY -= 1; maxY += 1; }

    const padX = (maxX - minX) * 0.06;
    const padY = (maxY - minY) * 0.06;
    minX -= padX; maxX += padX;
    minY -= padY; maxY += padY;

    const gridLines = [];
    for (let i = 0; i <= 3; i++) {
      const frac = i / 3;
      const gy = padTop + plotHeight - frac * plotHeight;
      const valY = minY + frac * (maxY - minY);
      gridLines.push(
        <g key={`y-${i}`}>
          <line
            x1={padLeft}
            y1={gy}
            x2={padLeft + plotWidth}
            y2={gy}
            stroke="#e2ddd3"
            strokeDasharray="3,3"
          />
          <text
            x={padLeft - 8}
            y={gy + 4}
            textAnchor="end"
            fontSize="10"
            className="fill-[#585d66] font-mono"
          >
            {formatTick(valY)}
          </text>
        </g>
      );

      const gx = padLeft + frac * plotWidth;
      const valX = minX + frac * (maxX - minX);
      gridLines.push(
        <g key={`x-${i}`}>
          <line
            x1={gx}
            y1={padTop}
            x2={gx}
            y2={padTop + plotHeight}
            stroke="#e2ddd3"
            strokeDasharray="3,3"
          />
          <text
            x={gx}
            y={padTop + plotHeight + 16}
            textAnchor="middle"
            fontSize="10"
            className="fill-[#585d66] font-mono"
          >
            {formatTick(valX)}
          </text>
        </g>
      );
    }

    const circles = validPoints.map((p, idx) => {
      const cx = padLeft + ((p.x - minX) / (maxX - minX)) * plotWidth;
      const cy = padTop + plotHeight - ((p.y - minY) / (maxY - minY)) * plotHeight;
      return (
        <circle
          key={idx}
          cx={cx}
          cy={cy}
          r="3.2"
          fill="#0f766e"
          fillOpacity="0.72"
          className="hover:fill-opacity-100 transition-opacity"
        >
          <title>{`${x_label}: ${p.x}, ${y_label}: ${p.y}`}</title>
        </circle>
      );
    });

    return (
      <>
        {gridLines}
        {circles}
      </>
    );
  };

  const renderBar = () => {
    const items = data
      .map((d) => ({
        cat: String(d[x_key] ?? ''),
        val: Number(d[y_key] ?? 0),
      }))
      .filter((d) => !isNaN(d.val));

    if (items.length === 0) return null;

    let minY = Math.min(0, Math.min(...items.map((d) => d.val)));
    let maxY = Math.max(0, Math.max(...items.map((d) => d.val)));
    if (minY === maxY) { maxY += 1; }
    maxY = maxY * 1.18;

    const gridLines = [];
    for (let i = 0; i <= 3; i++) {
      const frac = i / 3;
      const gy = padTop + plotHeight - frac * plotHeight;
      const valY = minY + frac * (maxY - minY);
      gridLines.push(
        <g key={`y-${i}`}>
          <line
            x1={padLeft}
            y1={gy}
            x2={padLeft + plotWidth}
            y2={gy}
            stroke="#e2ddd3"
            strokeDasharray="3,3"
          />
          <text
            x={padLeft - 8}
            y={gy + 4}
            textAnchor="end"
            fontSize="10"
            className="fill-[#585d66] font-mono"
          >
            {formatTick(valY)}
          </text>
        </g>
      );
    }

    const baseY = padTop + plotHeight - ((0 - minY) / (maxY - minY)) * plotHeight;
    gridLines.push(
      <line
        key="base"
        x1={padLeft}
        y1={baseY}
        x2={padLeft + plotWidth}
        y2={baseY}
        stroke="#cdc6b8"
        strokeWidth="1.2"
      />
    );

    const n = items.length;
    const slotWidth = plotWidth / n;
    const barWidth = Math.min(44, Math.max(14, slotWidth * 0.62));

    const maxChars = n <= 3 ? 22 : n <= 6 ? 13 : 9;

    const bars = items.map((item, i) => {
      const barX = padLeft + i * slotWidth + (slotWidth - barWidth) / 2;
      const valY = padTop + plotHeight - ((item.val - minY) / (maxY - minY)) * plotHeight;
      const barY = Math.min(baseY, valY);
      const barH = Math.max(2, Math.abs(baseY - valY));
      const labelY = item.val >= 0 ? barY - 5 : barY + barH + 12;
      const catLabel =
        item.cat.length > maxChars
          ? item.cat.slice(0, maxChars - 1) + '…'
          : item.cat;

      return (
        <g key={i}>
          <rect
            x={barX}
            y={barY}
            width={barWidth}
            height={barH}
            rx="4"
            fill="#0b5fff"
            className="hover:fill-[#0748cc] transition-colors"
          >
            <title>{`${x_label}: ${item.cat} | ${y_label}: ${item.val.toLocaleString()}`}</title>
          </rect>
          <text
            x={barX + barWidth / 2}
            y={labelY}
            textAnchor="middle"
            fontSize="10"
            fontWeight="600"
            className="fill-[#15171a] font-mono"
          >
            {formatTick(item.val)}
          </text>
          <text
            x={barX + barWidth / 2}
            y={padTop + plotHeight + 17}
            textAnchor="middle"
            fontSize="10"
            className="fill-[#585d66]"
          >
            {catLabel}
          </text>
        </g>
      );
    });

    return (
      <>
        {gridLines}
        {bars}
      </>
    );
  };

  const renderLine = () => {
    const items = data
      .map((d) => ({
        label: String(d[x_key] ?? ''),
        val: Number(d[y_key] ?? 0),
      }))
      .filter((d) => !isNaN(d.val));

    if (items.length === 0) return null;

    let minY = Math.min(...items.map((d) => d.val));
    let maxY = Math.max(...items.map((d) => d.val));
    if (minY === maxY) { minY -= 1; maxY += 1; }
    const padY = (maxY - minY) * 0.12;
    minY -= padY; maxY += padY;

    const gridLines = [];
    for (let i = 0; i <= 3; i++) {
      const frac = i / 3;
      const gy = padTop + plotHeight - frac * plotHeight;
      const valY = minY + frac * (maxY - minY);
      gridLines.push(
        <g key={`y-${i}`}>
          <line
            x1={padLeft}
            y1={gy}
            x2={padLeft + plotWidth}
            y2={gy}
            stroke="#e2ddd3"
            strokeDasharray="3,3"
          />
          <text
            x={padLeft - 8}
            y={gy + 4}
            textAnchor="end"
            fontSize="10"
            className="fill-[#585d66] font-mono"
          >
            {formatTick(valY)}
          </text>
        </g>
      );
    }

    const n = items.length;
    const coords = items.map((item, i) => {
      const cx = padLeft + (n === 1 ? plotWidth / 2 : (i / (n - 1)) * plotWidth);
      const cy = padTop + plotHeight - ((item.val - minY) / (maxY - minY)) * plotHeight;
      return { x: cx, y: cy, label: item.label, val: item.val };
    });

    const first = coords[0];
    const last = coords[coords.length - 1];
    const bottomY = padTop + plotHeight;
    let areaD = `M ${first.x} ${bottomY} L ${first.x} ${first.y}`;
    for (let i = 1; i < coords.length; i++) {
      areaD += ` L ${coords[i].x} ${coords[i].y}`;
    }
    areaD += ` L ${last.x} ${bottomY} Z`;

    let lineD = `M ${first.x} ${first.y}`;
    for (let i = 1; i < coords.length; i++) {
      lineD += ` L ${coords[i].x} ${coords[i].y}`;
    }

    const tickStep = Math.max(1, Math.ceil((n - 1) / 5));

    const points = coords.map((pt, idx) => {
      const isCompactTick =
        coords.length <= 12 || idx === 0 || idx === coords.length - 1 || idx % tickStep === 0;
      const maxChars = coords.length <= 8 ? 10 : 9;
      const segLabel =
        pt.label.length > maxChars ? pt.label.slice(0, maxChars - 1) + '…' : pt.label;
      return (
        <g key={idx}>
          <circle
            cx={pt.x}
            cy={pt.y}
            r={coords.length <= 12 ? 3.8 : 3.2}
            fill="#0b5fff"
            stroke="#ffffff"
            strokeWidth="1.8"
          >
            <title>{`${x_label}: ${pt.label} | ${y_label}: ${pt.val.toLocaleString()}`}</title>
          </circle>
          {coords.length <= 12 && (
            <text
              x={pt.x}
              y={pt.y - 7}
              textAnchor="middle"
              fontSize="10"
              fontWeight="600"
              className="fill-[#15171a] font-mono"
            >
              {formatTick(pt.val)}
            </text>
          )}
          {isCompactTick && (
            <text
              x={pt.x}
              y={padTop + plotHeight + 17}
              textAnchor={
                coords.length > 12 && idx === 0
                  ? 'start'
                  : coords.length > 12 && idx === coords.length - 1
                  ? 'end'
                  : 'middle'
              }
              fontSize="10"
              className="fill-[#585d66] font-mono"
            >
              {segLabel}
            </text>
          )}
        </g>
      );
    });

    return (
      <>
        {gridLines}
        <path d={areaD} fill="#0b5fff" fillOpacity="0.08" />
        <path
          d={lineD}
          fill="none"
          stroke="#0b5fff"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {points}
      </>
    );
  };

  return (
    <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] p-3.5 my-3">
      <div className="flex items-center justify-between gap-2 mb-2 px-1">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text)] min-w-0">
          {getChartIcon()}
          <span className="truncate">{title}</span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <span className="hidden sm:inline text-[10px] font-mono text-[var(--text-muted)] tabular-nums">
            {data.length} pts
          </span>
          <span className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 rounded bg-[var(--surface)] text-[var(--text-muted)] border border-[var(--border)]">
            {chart_type}
          </span>
        </div>
      </div>

      <div className="w-full overflow-hidden">
        <svg
          role="img"
          aria-label={title}
          viewBox={`0 0 ${width} ${height}`}
          className="w-full h-auto max-h-56 block"
          preserveAspectRatio="xMidYMid meet"
        >
          {chart_type === 'scatter' && renderScatter()}
          {chart_type === 'bar' && renderBar()}
          {chart_type === 'line' && renderLine()}

          <text
            x={padLeft + plotWidth / 2}
            y={height - 8}
            textAnchor="middle"
            fontSize="10.5"
            fontWeight="600"
            className="fill-[#585d66]"
          >
            {x_label}
          </text>
          <text
            x={14}
            y={padTop + plotHeight / 2}
            textAnchor="middle"
            fontSize="10.5"
            fontWeight="600"
            className="fill-[#585d66]"
            transform={`rotate(-90 14 ${padTop + plotHeight / 2})`}
          >
            {y_label}
          </text>
        </svg>
      </div>
      <div className="mt-1.5 pt-1.5 border-t border-[var(--border)]/60 flex items-center justify-between text-[10px] font-mono text-[var(--text-muted)] px-1">
        <span>Plotted strictly from computed Python values</span>
        <span className="hidden sm:inline">{x_label} vs {y_label}</span>
      </div>
    </div>
  );
};
