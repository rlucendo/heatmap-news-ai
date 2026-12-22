// Names of the horizons and the types, from the rubric.

// Shorter names, for the filters and the blocks of the map.
const SHORT = { source: "Sources", lab: "Labs" };
// What a single story is.
const ONE = { tool: "Tool", model: "Model", research: "Research", source: "Source", news: "News", lab: "Lab" };

export const typeLabel = (rubric, type) => SHORT[type] ?? rubric.types[type]?.label ?? type;
export const horizonLabel = (rubric, horizon) => rubric.horizons[horizon].label;
export const typeName = (rubric, type) => ONE[type] ?? typeLabel(rubric, type);
