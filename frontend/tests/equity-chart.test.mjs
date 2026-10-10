import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";

// Transpile the production helper itself, so this runs on the repository's Node 20 minimum.
const source = readFileSync(new URL("../app/lib/equity-chart.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 },
}).outputText;
const { sharedEquityScale, linePoints } = await import(
  `data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`
);

test("10% and 0.2% losses have different heights on the same money scale", () => {
  const strategy = [1000, 950, 900];
  const benchmark = [1000, 999, 998];
  const scale = sharedEquityScale(strategy, benchmark);
  assert.deepEqual(scale, { minimum: 900, maximum: 1000 });
  assert.notEqual(linePoints(strategy, scale), linePoints(benchmark, scale));
  const strategyY = linePoints(strategy, scale).split(" ").at(-1).split(",")[1];
  const benchmarkY = linePoints(benchmark, scale).split(" ").at(-1).split(",")[1];
  assert.equal(Number(strategyY), 220);
  assert.ok(Number(benchmarkY) < 10);
});

test("a constant comparison uses a finite common scale", () => {
  const scale = sharedEquityScale([1000, 1000], [1000, 1000]);
  assert.equal(linePoints([1000, 1000], scale), "0,220 1000,220");
});
