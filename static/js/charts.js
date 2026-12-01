/* Lightweight offline HTML5 Canvas charts (Bar+Line & Doughnut) */
(function (global) {
  function setupCanvas(canvas) {
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(300, rect.width || 600);
    const h = Math.max(220, rect.height || 280);
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, w, h);
    return { ctx, w, h };
  }

  function fmtMoneyShort(v) {
    if (Math.abs(v) >= 1000) return "$" + (v / 1000).toFixed(1) + "k";
    return "$" + Math.round(v);
  }

  function drawBarLineChart(canvasId, labels, barValues, lineValues, barLabel, lineLabel) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !labels || !labels.length) return;
    const { ctx, w, h } = setupCanvas(canvas);
    const pad = { top: 34, right: 20, bottom: 50, left: 62 };
    const cw = w - pad.left - pad.right;
    const ch = h - pad.top - pad.bottom;

    const maxVal = Math.max(10, ...barValues, ...(lineValues || [0]));
    const minVal = Math.min(0, ...barValues, ...(lineValues || [0]));
    const range = maxVal - minVal || 1;
    const yOf = (v) => pad.top + ch - ((v - minVal) / range) * ch;

    // Grid lines
    ctx.strokeStyle = "#e2e8f0";
    ctx.fillStyle = "#64748b";
    ctx.font = "11px Segoe UI, sans-serif";
    ctx.textAlign = "right";
    for (let i = 0; i <= 4; i++) {
      const val = minVal + (range * i) / 4;
      const y = yOf(val);
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillText(fmtMoneyShort(val), pad.left - 8, y + 4);
    }

    // Legend
    ctx.textAlign = "left";
    ctx.fillStyle = "#2563eb";
    ctx.fillRect(pad.left, 8, 12, 12);
    ctx.fillStyle = "#0f172a";
    ctx.fillText(barLabel || "Doanh thu", pad.left + 18, 18);
    if (lineValues && lineValues.length) {
      ctx.fillStyle = "#059669";
      ctx.fillRect(pad.left + 120, 8, 12, 12);
      ctx.fillStyle = "#0f172a";
      ctx.fillText(lineLabel || "Lợi nhuận", pad.left + 138, 18);
    }

    const n = labels.length;
    const step = cw / n;
    const bw = Math.min(34, step * 0.56);
    const zeroY = yOf(0);

    // Bars
    barValues.forEach((v, i) => {
      const x = pad.left + step * i + (step - bw) / 2;
      const y = yOf(v);
      ctx.fillStyle = "rgba(37, 99, 235, 0.85)";
      ctx.fillRect(x, Math.min(y, zeroY), bw, Math.max(2, Math.abs(zeroY - y)));
    });

    // Line
    if (lineValues && lineValues.length) {
      ctx.strokeStyle = "#059669";
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      lineValues.forEach((v, i) => {
        const x = pad.left + step * i + step / 2;
        const y = yOf(v);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();

      lineValues.forEach((v, i) => {
        const x = pad.left + step * i + step / 2;
        const y = yOf(v);
        ctx.fillStyle = "#fff";
        ctx.strokeStyle = "#059669";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(x, y, 3.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      });
    }

    // X-axis labels
    ctx.fillStyle = "#475569";
    ctx.font = "11px Segoe UI, sans-serif";
    ctx.textAlign = "center";
    const skip = Math.ceil(n / 12);
    labels.forEach((lbl, i) => {
      if (i % skip !== 0 && i !== n - 1) return;
      const x = pad.left + step * i + step / 2;
      ctx.save();
      ctx.translate(x, h - 14);
      if (n > 10) ctx.rotate(-0.35);
      ctx.fillText(String(lbl), 0, 0);
      ctx.restore();
    });
  }

  function drawDoughnutChart(canvasId, labels, values) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !labels || !labels.length) return;
    const { ctx, w, h } = setupCanvas(canvas);
    const palette = ["#2563eb", "#059669", "#d97706", "#7c3aed", "#dc2626", "#0891b2"];
    const total = values.reduce((a, b) => a + Math.max(0, b), 0) || 1;
    const cx = Math.min(w * 0.34, h * 0.48);
    const cy = h * 0.5;
    const r = Math.min(cx - 16, cy - 16);

    let start = -Math.PI / 2;
    values.forEach((val, i) => {
      const slice = (Math.max(0, val) / total) * Math.PI * 2;
      ctx.fillStyle = palette[i % palette.length];
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, r, start, start + slice);
      ctx.closePath();
      ctx.fill();
      start += slice;
    });

    // Inner hole
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.arc(cx, cy, r * 0.54, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = "#0f172a";
    ctx.font = "bold 13px Segoe UI, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(fmtMoneyShort(total), cx, cy + 5);

    // Legend on right
    const lx = cx + r + 24;
    let ly = 42;
    ctx.textAlign = "left";
    labels.forEach((lbl, i) => {
      const pct = ((values[i] / total) * 100).toFixed(1);
      ctx.fillStyle = palette[i % palette.length];
      ctx.fillRect(lx, ly - 10, 12, 12);
      ctx.fillStyle = "#0f172a";
      ctx.font = "12px Segoe UI, sans-serif";
      ctx.fillText(`${lbl} (${pct}%)`, lx + 18, ly);
      ctx.fillStyle = "#64748b";
      ctx.fillText(`$${Number(values[i]).toLocaleString("en-US", { minimumFractionDigits: 2 })}`, lx + 18, ly + 15);
      ly += 42;
    });
  }

  global.SuperstoreCharts = { drawBarLineChart, drawDoughnutChart };
})(window);
