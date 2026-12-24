// The thirteen things the forge can really build. size is [w,h,d] metres, foot is the radius to keep clear.
const make = (id, name, category, size, foot) => Object.freeze({
  id, name, category, god: category === 'SANDBOX_WORLD' ? 'pele' : 'golem', size: Object.freeze(size), foot,
})
const F = 'FURNITURE_PROP', H = 'HOUSE_STRUCTURE', M = 'MOLDED_SCULPTURE', W = 'SANDBOX_WORLD'

export const CATALOG = Object.freeze([
  make('chair', 'Walnut high chair', F, [0.9, 1.6, 0.9], 0.6),
  make('table', 'Scholar’s table', F, [2.1, 1.4, 1.3], 1.2),
  make('lamp', 'Lantern post', F, [0.9, 2.7, 0.9], 0.5),
  make('bench', 'Stone-end bench', F, [2.4, 1.3, 1], 1.3),
  make('statue', 'Robed watcher', M, [1.8, 3.7, 1.7], 1.2),
  make('arch', 'Keystone arch', H, [4, 4.2, 1.2], 2.1),
  make('cottage', 'Timber cottage', H, [5.6, 5.2, 5], 3.6),
  make('tower', 'Watch tower', H, [3.6, 7.6, 3.6], 1.9),
  make('well', 'Roofed well', H, [2.6, 3.1, 2.6], 1.5),
  make('bridge', 'Arched footbridge', H, [6.6, 2.7, 2.4], 3.4),
  make('hill', 'Standing-stone hill', W, [10, 3.6, 10], 5),
  make('pond', 'Lotus pond', W, [10, 1.8, 10], 5),
  make('meadow', 'Flower meadow', W, [10, 1.1, 10], 5),
])

export const catalogItem = id => CATALOG.find(entry => entry.id === id) || null
