/** One colour per department, shared by the agent graph, avatars and cards. */
export const DEPARTMENT_COLORS = {
  'AI / Technology': '#fcee09',
  'Business / Economics': '#00f0ff',
  'Central Operations': '#ff2d95',
  Creative: '#00ff9c',
  Engineering: '#ff8a1f',
  Knowledge: '#4d7cff',
  'Meta Intelligence': '#b26bff',
  'World Intelligence': '#1fe0c0',
};

const FALLBACK = ['#fcee09', '#00f0ff', '#ff2d95', '#00ff9c', '#ff8a1f', '#4d7cff', '#b26bff', '#1fe0c0'];

export function departmentColor(department, index = 0) {
  return DEPARTMENT_COLORS[department] || FALLBACK[index % FALLBACK.length];
}
