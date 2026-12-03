// Keep invalid measurements as gaps instead of drawing invented zero angles.
export function kneeSegments(curve, key, duration) {
  if (!(duration > 0)) return [];
  const segments = [];
  let current = [], previous = -Infinity;
  for (const row of curve || []) {
    const t = row.time_sec, value = row[key];
    if (!Number.isFinite(t) || t < 0 || t > duration || t <= previous) continue;
    if (t - previous > 0.5 || !Number.isFinite(value) || value < 0 || value > 180) {
      if (current.length) segments.push(current.join(' '));
      current = [];
    }
    previous = t;
    if (Number.isFinite(value) && value >= 0 && value <= 180) {
      current.push(`${(40 + t / duration * 540).toFixed(2)},${(170 - value / 180 * 150).toFixed(2)}`);
    }
  }
  if (current.length) segments.push(current.join(' '));
  return segments;
}

export function nearestMeasurement(curve, time) {
  let best = null, distance = Infinity;
  for (const row of curve || []) {
    const gap = Math.abs(row.time_sec - time);
    if (Number.isFinite(row.time_sec) && gap < distance) { best = row; distance = gap; }
  }
  return distance <= 0.25 ? best : null;
}
