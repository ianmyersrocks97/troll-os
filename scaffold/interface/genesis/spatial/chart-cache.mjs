// Pure helpers for the World tree chart cache in space.mjs (no WebGL here).
// The identity is the whole layout, so a changed point or slot content never
// reuses a chart built from older world data.
export const chartIdentity = nodes => JSON.stringify(nodes)

// Keeps only charts for the live layouts plus the active one; drops the rest.
// ponytail: prunes on every warm pass; a per-world-version key would skip the stringify.
export function pruneCharts(charts, liveIds, activeId, drop = item => item.dispose()) {
  for (const [id, item] of charts) {
    if (liveIds.has(id) || id === activeId) continue
    drop(item)
    charts.delete(id)
  }
}
