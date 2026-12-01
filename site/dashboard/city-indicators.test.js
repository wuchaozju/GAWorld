const test = require("node:test");
const assert = require("node:assert/strict");
const {recovery} = require("./city-indicators.js");

test("recovery uses seven consecutive pre-event days and the first return to baseline", () => {
  const rows = Array.from({length:11}, (_, i) => ({day:i+1, span:1, settled:true, stress:0.4}));
  rows[7].stress = 0.9;
  rows[8].stress = 0.7;
  const read = row => row?.stress;
  assert.equal(recovery(rows, 8, read), 2);
  assert.equal(recovery(rows.slice(0, 9), 8, read), "pending");
  assert.equal(recovery(rows, 7, read), "missing");
  rows[8].span = 30;
  assert.equal(recovery(rows, 8, read), "missing");
});
