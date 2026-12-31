import test from "node:test";
import assert from "node:assert/strict";
import { parseAnswer } from "../src/lib/parseAnswer.ts";
import { fmtDate, fmtDateTime, hoursUntil, relativeDeadline, humanize, pct, normalizeRegistrationNumber } from "../src/lib/format.ts";

for (const [input, asked, expected] of [
  ["Chinchwad, Pune, 411033", "locality", {locality:"Chinchwad", taluka:"Pune", pincode:"411033"}],
  ["तालुका हवेली, पिन कोड ४११०३३", "taluka", {taluka:"हवेली", pincode:"411033"}],
  ["taluka Bhokar pin 431801", "locality", {taluka:"Bhokar", pincode:"431801"}],
  ["411033", "urgency", {pincode:"411033"}],
  ["१", "urgency", {urgency:1}], ["५", "urgency", {urgency:5}],
  ["0", "urgency", {}], ["6", "urgency", {}], ["minor","urgency",{urgency:2}],
  ["very urgent","urgency",{urgency:5}], ["गंभीर","urgency",{urgency:4}],
  ["000000","pincode",{}], ["1234567","pincode",{}], ["","locality",{}],
  ["not urgent","urgency",{urgency:2}], ["4.5","urgency",{}],
  ["पुणे","taluka",{taluka:"पुणे"}], ["411 033","pincode",{pincode:"411033"}],
  ["तालुका पुणे, पिन ४११ ०३३","taluka",{taluka:"पुणे",pincode:"411033"}],
  ["PIN 411 033, urgency 3","urgency",{pincode:"411033",urgency:3}],
  ["It is not very urgent","urgency",{urgency:2}],
  ["I would say 3 out of 5","urgency",{urgency:3}],
  ["४.५","urgency",{}], ["-3","urgency",{}], ["2 or 4","urgency",{}],
]) test(asked + " " + JSON.stringify(input), () => {
  assert.deepEqual(parseAnswer(input, asked, ["locality","taluka","pincode"]), expected);
});

test("missing and fractional display values", () => {
  for (const f of [fmtDate,fmtDateTime,humanize,pct]) assert.equal(f(null),"—");
  assert.equal(hoursUntil(null), null);
  assert.equal(relativeDeadline(null), "No deadline");
  assert.equal(pct(0), "0%");
  assert.equal(pct(0.986), "99%");
  assert.equal(humanize("HUMAN_REVIEW"), "Human review");
});
test("SLA display cutovers", t => {
  t.mock.method(Date,"now",()=>0);
  for (const [h,label] of [[-48,"overdue by 2 days"],[-1,"overdue by 1 h"],[47,"due in 47 h"],[48,"due in 2 days"]]) {
    assert.equal(relativeDeadline(new Date(h*3600000).toISOString()),label);
  }
});
test("normalizeRegistrationNumber", () => {
  assert.equal(normalizeRegistrationNumber("  sara-2026-k7m4p9  "), "SARA-2026-K7M4P9");
  assert.equal(normalizeRegistrationNumber("sara 2026 abcd23"), "SARA2026ABCD23");
  assert.equal(normalizeRegistrationNumber(null), "");
  assert.equal(normalizeRegistrationNumber(""), "");
});
