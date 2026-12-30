/**
 * Read a citizen's reply to a follow-up question ("Which taluka?") without
 * stuffing the whole text into one field. Pulls out what it can recognise:
 *
 *   "Haveli, pincode 411033"           -> taluka "Haveli", pincode "411033"
 *   "Shivaji Nagar, Haveli 411033"     -> locality "Shivaji Nagar", taluka "Haveli", pincode "411033"
 *   "taluka Bhokar pin 431801"         -> taluka "Bhokar", pincode "431801"
 *   "तालुका हवेली, पिन कोड ४११०३३"     -> taluka "हवेली", pincode "411033"
 *
 * Labelled parts go to their own field; the first unlabelled part answers the
 * question that was asked; a second unlabelled part fills the next missing place field.
 */
export type PlaceField = "locality" | "taluka" | "pincode";
export interface Parsed {
  locality?: string;
  taluka?: string;
  pincode?: string;
  urgency?: number;
}

const DEVANAGARI_DIGITS = "०१२३४५६७८९";
export const normaliseDigits = (s: string) => s.replace(/[०-९]/g, (d) => String(DEVANAGARI_DIGITS.indexOf(d)));

const LABELS: { field: PlaceField; re: RegExp }[] = [
  { field: "pincode", re: /(?:pin\s*-?\s*code|pincode|postal\s*code|zip|pin|पिन\s*कोड|पिनकोड|पिन)\s*(?:no\.?|number|is|:|-)?\s*/i },
  { field: "taluka", re: /(?:taluka|taluk|tal\.|tehsil|tahsil|तालुका|तहसील|तालुक)\s*(?:is|:|-)?\s*/i },
  { field: "locality", re: /(?:locality|area|colony|village|landmark|near|गाव|परिसर|इलाका|मोहल्ला|गांव)\s*(?:is|:|-)?\s*/i },
];
// Label words start a new part even without a comma: "taluka Bhokar pin 431801".
const LABEL_START = /\s+(?=(?:pin\s*-?\s*code|pincode|postal\s*code|pin|taluka|taluk|tehsil|tahsil|locality|village|landmark|near|पिन|तालुका|तहसील|गाव|परिसर|इलाका)(?:\s|:|$))/gi;

const FILLER = /^(?:it\s*is|it's|its|is|the|my|our|in|at|of|and|हे|है|आहे|मध्ये|में)$/i;

function clean(part: string): string {
  return part
    .replace(/\b(?:it\s*is|it's|this\s*is)\b/gi, "")
    .replace(/[.;:!?]+$/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .split(" ")
    .filter((w) => !FILLER.test(w))
    .join(" ")
    .slice(0, 100);
}

// Indic vowel signs and viramas are combining marks between letters.
const looksLikePlace = (s: string) => /\p{L}\p{M}*\p{L}/u.test(s);
const titleCase = (s: string) => s.replace(/(^|\s)([a-z])/g, (_, a, b) => a + b.toUpperCase());

export function parseAnswer(raw: string, asked: PlaceField | "urgency" | null, stillMissing: PlaceField[] = []): Parsed {
  const out: Parsed = {};
  let text = normaliseDigits(raw).trim();

  // 1. A six-digit Indian PIN anywhere, with or without a label.
  const pin = text.match(/(?:^|\D)([1-9]\d{2}[\p{Zs}\t]?\d{3})(?!\d)/u);
  if (pin) {
    out.pincode = pin[1].replace(/\s/g, "");
    text = text.replace(pin[1], " ");
  }

  // 2. Urgency typed instead of tapped.
  if (asked === "urgency") {
    // Ask again on fractions, signed ratings and ambiguous ranges.
    text = text.trim();
    if (/\d/.test(text)) {
      const rating = text.match(/^(?:[^\d+\-/]*[\s:=])?([1-5])(?:\s*(?:\/|out of)\s*5)?\b[^\d/]*$/i);
      if (rating) out.urgency = Number(rating[1]);
    } else if (/emergency|danger|immediately|खूप|बहुत|तातडी|तुरंत/i.test(text)) out.urgency = 5;
    else if (/\bnot\s*(?:very\s+)?urgent\b/i.test(text)) out.urgency = 2;
    else if (/very\s*urgent/i.test(text)) out.urgency = 5;
    else if (/urgent|serious|गंभीर/i.test(text)) out.urgency = 4;
    else if (/minor|small|can\s*wait|थांबू|रुक/i.test(text)) out.urgency = 2;
    return out;
  }

  // 3. Split into parts and assign labelled ones.
  const parts = text.replace(LABEL_START, ",").split(/[,;\n/|]+|\s+-\s+/).map((p) => p.trim()).filter(Boolean);
  const unlabelled: string[] = [];
  for (const part of parts) {
    const label = LABELS.find((l) => l.re.test(part) && part.search(l.re) === 0);
    if (label) {
      const value = clean(part.replace(label.re, ""));
      if (label.field !== "pincode" && looksLikePlace(value) && !out[label.field]) out[label.field] = titleCase(value);
      continue;
    }
    const value = clean(part);
    if (value && looksLikePlace(value)) unlabelled.push(titleCase(value));
  }

  // 4. Unlabelled parts: first answers the question, the rest fill other missing place fields in order.
  const targets: PlaceField[] = [];
  if (asked && asked !== "pincode" && !out[asked]) targets.push(asked);
  for (const f of stillMissing) if (f !== "pincode" && f !== asked && !out[f] && !targets.includes(f)) targets.push(f);
  unlabelled.forEach((value, i) => {
    const field = targets[i];
    if (field) out[field] = value;
  });
  return out;
}
