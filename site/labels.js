// Names of the horizons and the types, from the rubric.

// Shorter names, for the filters and the blocks of the map.
const SHORT = { source: "Sources", lab: "Labs" };

export const typeLabel = (rubric, type) => SHORT[type] ?? rubric.types[type]?.label ?? type;
export const horizonLabel = (rubric, horizon) => rubric.horizons[horizon].label;
