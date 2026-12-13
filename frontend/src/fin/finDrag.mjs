// Pure maths for the draggable Fin: snap to the nearest side edge, keep fully on screen.
export function snapOffset(offset, rect, viewport, margin = 16) {
  let { x, y } = offset;
  const centre = rect.left + rect.width / 2;
  x += centre < viewport.width / 2 ? margin - rect.left : (viewport.width - margin) - rect.right;
  if (rect.top < margin) y += margin - rect.top;
  else if (rect.bottom > viewport.height - margin) y -= rect.bottom - (viewport.height - margin);
  return { x: Math.round(x), y: Math.round(y) };
}

export function readOffset(storage, key) {
  try {
    const v = JSON.parse(storage?.getItem(key) || 'null');
    return v && Number.isFinite(v.x) && Number.isFinite(v.y) ? { x: v.x, y: v.y } : { x: 0, y: 0 };
  } catch { return { x: 0, y: 0 }; }
}

export function saveOffset(storage, key, offset) {
  try { storage?.setItem(key, JSON.stringify(offset)); } catch { /* storage unavailable: position is per session */ }
}
