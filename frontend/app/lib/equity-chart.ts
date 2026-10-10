/** Map monetary series to one shared vertical scale. */
export function sharedEquityScale(strategy: number[], benchmark: number[]) {
  const values = [...strategy, ...benchmark];
  if (values.length === 0) return { minimum: 0, maximum: 1 };
  return { minimum: Math.min(...values), maximum: Math.max(...values) };
}

export function linePoints(
  values: number[],
  scale: { minimum: number; maximum: number },
  width = 1000,
  height = 220,
) {
  if (values.length < 2) return "";
  const range = scale.maximum - scale.minimum || 1;
  return values
    .map((value, index) => {
      const x = (index / (values.length - 1)) * width;
      const y = height - ((value - scale.minimum) / range) * height;
      return `${x},${y}`;
    })
    .join(" ");
}
