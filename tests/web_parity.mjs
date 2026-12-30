// Runs functions of web/js/labels.js and web/js/seerr.js for tests/test_web_parity.py:
// stdin [[name, [args]], …] -> stdout [result, …]
import * as labels from "../web/js/labels.js";
import * as seerr from "../web/js/seerr.js";

const rules = { ...labels, ...seerr };
let text = "";
for await (const chunk of process.stdin) text += chunk;
const revive = { endsAt: ([item, from, now]) => [item, from, new Date(now)] };
const out = JSON.parse(text).map(([name, args]) => rules[name](...(revive[name] ? revive[name](args) : args)));
process.stdout.write(JSON.stringify(out.map((r) => (r === undefined ? null : r))));
