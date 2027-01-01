// Browser-safe shim for node:util used by transitive Horror Haunt sandbox modules:
// flood-rise-warning.cjs (types.isProxy), monster-control-runtime.cjs (types.isMap),
// profession-faith-leader-runtime.cjs (types.isMap).

export const types = {
  isProxy() {
    return false
  },
  isMap(value) {
    return value instanceof Map
  },
}

export default { types }
