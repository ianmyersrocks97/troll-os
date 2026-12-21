import assert from 'node:assert/strict'
import test from 'node:test'
import {chartIdentity, pruneCharts} from './chart-cache.mjs'

test('same zoom with changed point or slot content gives a new chart and disposes the old one', () => {
  const layout = (point, title) => [{id: 'r1', point, slots: [{id: 'd1', title}]}]
  const before = layout([0.1, 0.2], 'old')
  const after = layout([0.3, 0.2], 'new')
  assert.notEqual(chartIdentity(before), chartIdentity(after))

  const disposed = []
  const charts = new Map([[chartIdentity(before), {nodes: before, dispose: () => disposed.push('old')}]])
  const nextId = chartIdentity(after)
  charts.set(nextId, {nodes: after, dispose: () => disposed.push('new')})
  pruneCharts(charts, new Set([nextId]), nextId)

  assert.deepEqual([...charts.keys()], [nextId])
  assert.deepEqual(disposed, ['old'])
})
