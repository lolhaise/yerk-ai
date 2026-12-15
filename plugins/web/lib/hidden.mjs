// The characters a screen does not show and a model still reads, taken out of what reaches the model: Unicode TAG
// characters (U+E0000 to U+E007F), which spell out ASCII invisibly, and the bidirectional controls (U+202A to U+202E,
// U+2066 to U+2069), which make a line read one way on screen and another way to the model. A subdivision flag (U+1F3F4,
// tag characters U+E0020 to U+E007E, then U+E007F, as an emoji flag like Scotland's is spelled) is kept whole; ZWJ and
// ZWNJ (U+200D, U+200C), which emoji sequences and several scripts need, and everything else are kept. Yerk's own tools
// hold the same rule (yerk_ai/hidden.py).
const HIDDEN = String.raw`[\u{E0000}-\u{E007F}\u{202A}-\u{202E}\u{2066}-\u{2069}]`;
const ANY = new RegExp(HIDDEN, "u");
const RX = new RegExp(String.raw`(\u{1F3F4}[\u{E0020}-\u{E007E}]+\u{E007F})|${HIDDEN}`, "gu");
const plain = (v) => v !== null && typeof v === "object" && [Object.prototype, null].includes(Object.getPrototypeOf(v));

// `value` with the hidden characters out of every string in it, through nested arrays and plain objects (their keys
// too); the very same value wherever nothing in it changed, so a caller can tell a result with nothing to remove.
export function hiddenOut(value) {
  if (typeof value === "string") {
    if (!ANY.test(value)) return value;
    const kept = value.replace(RX, (_, flag) => flag ?? "");
    return kept === value ? value : kept;
  }
  if (Array.isArray(value)) {
    const items = value.map((v) => hiddenOut(v));
    return items.every((v, i) => v === value[i]) ? value : items;
  }
  if (!plain(value)) return value;
  const entries = Object.entries(value);
  const pairs = entries.map(([k, v]) => [hiddenOut(k), hiddenOut(v)]);
  return pairs.every(([k, v], i) => k === entries[i][0] && v === entries[i][1]) ? value : Object.fromEntries(pairs);
}
