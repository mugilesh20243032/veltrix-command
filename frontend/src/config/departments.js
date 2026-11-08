/**
 * Department colours come from /api/catalog (one per department). This is only the palette used for a
 * department the catalog does not know yet, or before it has loaded.
 */
const FALLBACK = ['#fcee09', '#00f0ff', '#ff2d95', '#00ff9c', '#ff8a1f', '#4d7cff', '#b26bff', '#1fe0c0'];

export function fallbackDepartmentColor(index = 0) {
  return FALLBACK[Math.abs(index) % FALLBACK.length];
}
