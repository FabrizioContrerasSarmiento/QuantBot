import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";

const source = readFileSync(new URL("../app/lib/live-trading-state.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 },
}).outputText;
const { resolveLiveTradingState } = await import(
  `data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`
);

test("boolean values select enabled and disabled explicitly", () => {
  assert.equal(resolveLiveTradingState({ live_trading_enabled: false }, null), "DESACTIVADO");
  assert.equal(resolveLiveTradingState({ live_trading_enabled: true }, null), "ACTIVADO");
});

test("missing or invalid configuration stays unknown", () => {
  assert.equal(resolveLiveTradingState(null, null), "DESCONOCIDO");
  assert.equal(resolveLiveTradingState({}, null), "DESCONOCIDO");
  assert.equal(resolveLiveTradingState({ live_trading_enabled: "false" }, null), "DESCONOCIDO");
});

test("network failure cannot reuse a previously verified value", () => {
  assert.equal(
    resolveLiveTradingState({ live_trading_enabled: false }, "Sin conexión con el backend"),
    "DESCONOCIDO",
  );
  assert.equal(resolveLiveTradingState(null, "Sin conexión con el backend"), "DESCONOCIDO");
});
