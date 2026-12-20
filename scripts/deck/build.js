// Builds docs/07-executive-deck.pptx: the 10-slide executive deck for the (fictional)
// Ridgeline Components steering committee. Figures come from docs/03-roi-model.xlsx and
// docs/evaluation/. Run: cd scripts/deck && npm install && npm run build
const path = require("path");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require("./apply_theme.js");

const OUT = path.resolve(__dirname, "../../docs/07-executive-deck.pptx");

// Ledger green for money that moves, amber for SAP's payment block, clay red for risk.
const THEME = {
  name: "Ridgeline Ledger",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1B2A27", lt1: "FFFFFF", dk2: "12352F", lt2: "EEF3F0",
    accent1: "1F6F5C", accent2: "D99A00", accent3: "B5473A", accent4: "6B8F86",
    accent5: "2F4858", accent6: "A7C4B8", hlink: "1F6F5C", folHlink: "6B8F86",
  },
};
const HEX = THEME.colors;

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5 in
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "P2P Copilot for SAP S/4HANA: executive briefing";
pres.author = "Zayd Sayeed";
pres.company = "Portfolio project";
const C = pres.SchemeColor;

const W = 13.333;
const M = 0.6; // margin
const FOOT = "Fictional client and figures, for a portfolio project. Not affiliated with SAP.";

// ------------------------------------------------------------------ layouts
pres.defineSlideMaster({
  title: "DARK",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: M, y: 2.2, w: 12.0, h: 1.9,
      fontFace: THEME.headFontFace, fontSize: 44, bold: true, color: C.background1, valign: "bottom", align: "left", margin: 0 },
      text: "Title" } },
    { placeholder: { options: { name: "body", type: "body", x: M, y: 4.3, w: 11.0, h: 1.6,
      fontSize: 20, color: C.accent6, valign: "top", margin: 0 }, text: "Subtitle" } },
    { text: { text: FOOT, options: { x: M, y: 6.85, w: 9, h: 0.3, fontSize: 10, color: C.accent6, margin: 0 } } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  margin: [0.5, M, 0.6, M],
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: M, y: 0.4, w: W - 2 * M, h: 1.0,
      fontFace: THEME.headFontFace, fontSize: 28, bold: true, color: C.text2, valign: "top", align: "left", margin: 0 },
      text: "Title" } },
    { text: { text: FOOT, options: { x: M, y: 7.0, w: 9, h: 0.3, fontSize: 10, color: C.accent4, margin: 0 } } },
  ],
  slideNumber: { x: W - M - 0.6, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: C.accent4, align: "right" },
});

// ------------------------------------------------------------------ helpers
let n = 0;
const id = (s) => `${s}-${++n}`;

function chip(slide, text, x, y, color, opts = {}) {
  // The motif: a status pill, like SAP's payment-block status on an invoice.
  const w = opts.w || Math.max(0.9, 0.11 * text.length + 0.4);
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
    x, y, w, h: 0.34, rectRadius: 0.17, fill: { color }, line: { color, width: 0 }, objectName: id("chip"),
  });
  slide.addText(text, {
    x, y, w, h: 0.34, fontSize: 12, bold: true, color: opts.textColor || C.background1, align: "center",
    valign: "middle", margin: 0, isTextBox: true, objectName: id("chip-text"),
  });
  return w;
}

function stat(slide, value, label, x, y, w, color) {
  slide.addText(value, { x, y, w, h: 1.0, fontFace: THEME.headFontFace, fontSize: 54, bold: true, color,
    margin: 0, valign: "bottom", isTextBox: true, objectName: id("stat") });
  slide.addText(label, { x, y: y + 1.05, w, h: 0.8, fontSize: 15, color: C.text1, margin: 0, valign: "top",
    isTextBox: true, objectName: id("stat-label") });
}

function card(slide, x, y, w, h, fill = C.background2) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: fill },
    line: { color: fill, width: 0 }, objectName: id("card") });
}

const sec = (title) => pres.addSection({ title });

// ------------------------------------------------------------------ 1. title
sec("Opening");
let s = pres.addSlide({ masterName: "DARK", sectionTitle: "Opening" });
s.addText("Clearing blocked invoices in SAP, without letting a model pay anyone", { placeholder: "title" });
s.addText("P2P Copilot for SAP S/4HANA. Steering committee briefing, Ridgeline Components", { placeholder: "body" });
chip(s, "Payment block R", M, 1.5, C.accent2, { textColor: C.text1 });
chip(s, "Released by a person", M + 2.1, 1.5, C.accent1);
s.addNotes("Purpose of the meeting: a decision to fund a three-week discovery. The title states the design principle: the copilot speeds up the people who clear blocked invoices; it never decides a payment itself.");

// ------------------------------------------------------------------ 2. the answer
sec("Recommendation");
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recommendation" });
s.addText("Fund three weeks of discovery: the case is strong, but it rests on two numbers we have not measured", { placeholder: "title" });
const sw = (W - 2 * M - 0.6) / 3;
stat(s, "$1.5M", "3-year net present value, base case, on a $210K build", M, 1.9, sw, C.accent1);
stat(s, "5 months", "Payback in the base case", M + sw + 0.3, 1.9, sw, C.accent1);
stat(s, "($240K)", "Conservative case without contract leakage: it does not pay back in 3 years", M + 2 * (sw + 0.3), 1.9, sw, C.accent3);
card(s, M, 4.45, W - 2 * M, 2.2);
s.addText([
  { text: "What we know: ", options: { bold: true } },
  { text: "the copilot blocks every planted defect that standard MIRO misses, and the AI costs about $32 a year to run.", options: { breakLine: true } },
  { text: "What we must measure first: ", options: { bold: true } },
  { text: "how often Ridgeline is billed above contract price, and how many erroneous payments get through today.", options: { breakLine: true } },
  { text: "The ask: ", options: { bold: true } },
  { text: "three weeks, read-only SAP access, and three clerks for a one-week time study.", options: {} },
], { x: M + 0.35, y: 4.65, w: W - 2 * M - 0.7, h: 1.8, fontSize: 17, color: C.text1, valign: "top",
  paraSpaceAfter: 8, margin: 0, isTextBox: true, objectName: id("summary") });
s.addNotes("Lead with the honest range. In the base case the investment pays back within half a year. But the conservative case, if we leave out contract leakage, never pays back. That is why the recommendation is discovery, not a build: measure the two uncertain lines on a year of Ridgeline's own SAP history, then decide at Gate 1.");

// ------------------------------------------------------------------ 3. the problem
sec("The problem");
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "The problem" });
s.addText("One in five invoices stops in MIRO, and each one costs a clerk four screens and an email", { placeholder: "title" });
stat(s, "21,600", "blocked invoices a year (20% of 108,000)", M, 1.7, 3.6, C.accent2);
stat(s, "15 min", "of clerk time each, about 5,400 hours a year", M, 3.6, 3.6, C.accent2);
const steps = [
  ["ME23N", "Open the purchase order"],
  ["MB51", "Find the goods receipt"],
  ["MIR4", "Read the invoice"],
  ["Contract", "Look up the agreed price"],
  ["Email", "Ask the buyer, wait days"],
  ["MRBR", "Release and note why"],
];
const fx = 4.9, fw = (W - M - fx - 0.25 * 2) / 3, fh = 1.85;
steps.forEach(([code, what], i) => {
  const col = i % 3, row = Math.floor(i / 3);
  const x = fx + col * (fw + 0.25), y = 1.7 + row * (fh + 0.3);
  card(s, x, y, fw, fh);
  chip(s, code, x + 0.25, y + 0.3, C.text2, { w: 1.35 });
  s.addText(what, { x: x + 0.25, y: y + 0.85, w: fw - 0.5, h: 0.8, fontSize: 17, color: C.text1, margin: 0,
    valign: "top", isTextBox: true, objectName: id("step") });
});
s.addText("Source: client brief (discovery interviews). Industry average block rate is 22%; best-in-class teams run at 9% (Ardent Partners, 2025).",
  { x: M, y: 6.3, w: W - 2 * M, h: 0.45, fontSize: 11, italic: true, color: C.accent4, margin: 0, isTextBox: true, objectName: id("src") });
s.addNotes("Walk the six steps. Every blocked invoice means opening the PO, the receipt and the invoice on separate screens, checking the contract by hand, and usually waiting on an email. Most of them get released anyway; the supervisor's quote in discovery was 'half my team's day'.");

// ------------------------------------------------------------------ 4. what SAP misses
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "The problem" });
s.addText("Standard MIRO lets a third of defective invoices through, including every duplicate", { placeholder: "title" });
s.addChart(pres.charts.BAR, [
  { name: "Standard SAP MIRO", labels: ["Defective invoices blocked", "Blocked for the right reason"], values: [63.8, 54.9] },
  { name: "P2P Copilot", labels: ["Defective invoices blocked", "Blocked for the right reason"], values: [100, 100] },
], {
  x: M, y: 1.65, w: 7.2, h: 4.85, barDir: "col", barGrouping: "clustered", barGapWidthPct: 60,
  chartColors: [HEX.accent4, HEX.accent1], showValue: true, dataLabelPosition: "outEnd",
  dataLabelFormatCode: '0.0"%"', dataLabelFontSize: 14, dataLabelColor: HEX.dk1, dataLabelFontFace: "+mn-lt",
  valAxisHidden: true, valAxisMaxVal: 115, valAxisMinVal: 0, valGridLine: { style: "none" },
  catAxisLabelColor: HEX.dk1, catAxisLabelFontSize: 14, catAxisLabelFontFace: "+mn-lt", catGridLine: { style: "none" },
  showLegend: true, legendPos: "t", legendFontSize: 14, legendFontFace: "+mn-lt", legendColor: HEX.dk1,
  showTitle: true, title: "2,000 labeled invoices, 719 with a planted defect", titleFontSize: 14,
  titleColor: HEX.dk1, titleFontFace: "+mn-lt", objectName: id("chart-recall"),
});
card(s, 8.2, 1.65, W - M - 8.2, 4.85);
s.addText("Never caught by standard MIRO", { x: 8.5, y: 1.9, w: 4.0, h: 0.4, fontSize: 18, bold: true, color: C.text2,
  margin: 0, isTextBox: true, objectName: id("miss-head") });
s.addText([
  { text: "Duplicates with a re-keyed number (INV-5123 vs 5123)", options: { bullet: true, breakLine: true } },
  { text: "Prices above contract, when the PO was already wrong", options: { bullet: true, breakLine: true } },
  { text: "Changed supplier bank details", options: { bullet: true, breakLine: true } },
  { text: "Invoices dated before the PO", options: { bullet: true, breakLine: true } },
  { text: "Missing supplier tax ID", options: { bullet: true } },
], { x: 8.5, y: 2.45, w: 4.0, h: 3.0, fontSize: 16, color: C.text1, paraSpaceAfter: 10, margin: 0, valign: "top",
  isTextBox: true, objectName: id("miss-list") });
s.addText("Baseline reproduces out-of-the-box MIRO: tolerance keys PP, DQ, DW, BD and SAP's exact duplicate check. Synthetic data; see docs/evaluation/matching.md.",
  { x: 8.5, y: 5.45, w: 4.0, h: 0.9, fontSize: 11, italic: true, color: C.accent4, margin: 0, valign: "top", isTextBox: true, objectName: id("src") });
s.addNotes("This is measured, on synthetic data: standard SAP's tolerance keys catch price and quantity variances perfectly, but five kinds of defect have no SAP key at all. The copilot's 100% is a consistency check, because the generator and the engine share the same rules; the gap to standard SAP is the point.");

// ------------------------------------------------------------------ 5. how it works
sec("The solution");
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "The solution" });
s.addText("Rules decide whether an invoice is blocked; the model only reads and explains", { placeholder: "title" });
const flow = [
  ["Read", "Docling and IBM Granite read the PDF. Every value must appear in the document and add up, or a person checks it.", C.accent5],
  ["Match", "Deterministic code: SAP tolerance keys, contract price, fuzzy duplicates, bank changes. No model involved.", C.text2],
  ["Explain", "Granite explains the block, recommends an allowed action and cites the policy section.", C.accent1],
  ["Decide", "A clerk or supervisor releases or rejects, within the authority of policy 5.2. Logged.", C.accent2],
];
const cw = (W - 2 * M - 3 * 0.35) / 4;
flow.forEach(([head, body, color], i) => {
  const x = M + i * (cw + 0.35);
  s.addShape(pres.shapes.OVAL, { x: x + cw / 2 - 0.55, y: 1.7, w: 1.1, h: 1.1, fill: { color }, line: { color, width: 0 }, objectName: id("dot") });
  s.addText(String(i + 1), { x: x + cw / 2 - 0.55, y: 1.7, w: 1.1, h: 1.1, fontFace: THEME.headFontFace, fontSize: 36, bold: true,
    color: i === 3 ? C.text1 : C.background1, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: id("dot-n") });
  if (i < 3) {
    s.addShape(pres.shapes.LINE, { x: x + cw / 2 + 0.7, y: 2.25, w: cw - 1.05, h: 0, line: { color: HEX.accent4, width: 2, endArrowType: "triangle" }, objectName: id("arrow") });
  }
  card(s, x, 3.05, cw, 2.55);
  s.addText(head, { x: x + 0.25, y: 3.25, w: cw - 0.5, h: 0.5, fontFace: THEME.headFontFace, fontSize: 22, bold: true, color: C.text2,
    margin: 0, isTextBox: true, objectName: id("flow-head") });
  s.addText(body, { x: x + 0.25, y: 3.85, w: cw - 0.5, h: 1.6, fontSize: 15, color: C.text1, margin: 0, valign: "top",
    isTextBox: true, objectName: id("flow-body") });
});
s.addText("Reads SAP through released OData APIs only (purchase orders, goods receipts, supplier invoices, business partners): no change to the SAP core.",
  { x: M, y: 6.0, w: W - 2 * M, h: 0.45, fontSize: 13, color: C.accent4, margin: 0, isTextBox: true, objectName: id("clean-core") });
s.addNotes("The one design decision to remember: arithmetic and payment decisions stay in deterministic code an auditor can test. The model does the two things it is good at, reading messy documents and writing explanations, and both outputs are checked before anyone sees them.");

// ------------------------------------------------------------------ 6. controls
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "The solution" });
s.addText("Every AI output is checked before anyone sees it, and every decision is on the record", { placeholder: "title" });
const controls = [
  ["Grounded extraction", "A value the model reads must appear in the invoice text; lines must sum to the total. Otherwise manual review."],
  ["Allowed actions only", "A duplicate can only ever get “reject”. The model cannot recommend outside a fixed list per exception type."],
  ["No invented numbers", "Every number in an explanation must exist in the facts or the cited policy, or a rule-based text is shown."],
  ["Authority in code", "Clerks release under $1,000 and never a fraud-risk block. Refused attempts are logged for audit."],
  ["Read-only data questions", "Questions in plain English run as SQL under a database role that can only read five views."],
  ["Full trail", "Model, prompt version, tokens and pass or fail for every call; who decided what and why, append-only."],
];
const gw = (W - 2 * M - 2 * 0.3) / 3, gh = 2.1;
controls.forEach(([head, body], i) => {
  const x = M + (i % 3) * (gw + 0.3), y = 1.75 + Math.floor(i / 3) * (gh + 0.3);
  card(s, x, y, gw, gh);
  s.addText(head, { x: x + 0.3, y: y + 0.25, w: gw - 0.6, h: 0.45, fontSize: 19, bold: true, color: C.text2, margin: 0,
    isTextBox: true, objectName: id("ctl-head") });
  s.addText(body, { x: x + 0.3, y: y + 0.8, w: gw - 0.6, h: gh - 1.0, fontSize: 15, color: C.text1, margin: 0, valign: "top",
    isTextBox: true, objectName: id("ctl-body") });
});
s.addNotes("For the Controller and internal audit. Each control maps to a risk in docs/06-risk-and-responsible-ai.md. A failed check never blocks the clerk: extraction falls back to manual entry, the explanation to a rule-based one, the policy assistant to a refusal that says who to ask.");

// ------------------------------------------------------------------ 7. value
sec("The value");
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "The value" });
s.addText("$879K a year in the base case, but more than half of it is the line we are least sure of", { placeholder: "title" });
s.addChart(pres.charts.BAR, [{
  name: "Base case, $ thousands a year",
  labels: ["Handling effort (high confidence)", "Erroneous payments avoided (medium)", "Early-payment discounts (medium)", "Contract overbilling recovered (low)"],
  values: [75, 243, 43, 518],
}], {
  x: M, y: 1.65, w: 8.0, h: 4.85, barDir: "bar", barGapWidthPct: 45,
  chartColors: [HEX.accent1, HEX.accent4, HEX.accent4, HEX.accent2], invertedColors: [HEX.accent1],
  showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: '"$"#,##0"K"', dataLabelFontSize: 14,
  dataLabelColor: HEX.dk1, dataLabelFontFace: "+mn-lt", valAxisHidden: true, valAxisMaxVal: 620, valAxisMinVal: 0,
  valGridLine: { style: "none" }, catAxisLabelColor: HEX.dk1, catAxisLabelFontSize: 14, catAxisLabelFontFace: "+mn-lt",
  catGridLine: { style: "none" }, catAxisOrientation: "maxMin", showLegend: false,
  showTitle: true, title: "Annual benefit by lever, base case ($ thousands)", titleFontSize: 14, titleColor: HEX.dk1,
  titleFontFace: "+mn-lt", objectName: id("chart-value"),
});
card(s, 9.0, 1.65, W - M - 9.0, 4.85);
s.addText([
  { text: "Lead with handling effort.", options: { bold: true, breakLine: true } },
  { text: "3,240 clerk hours a year (1.8 FTE). A one-week time study confirms it.", options: { breakLine: true } },
  { text: " ", options: { breakLine: true } },
  { text: "Size leakage before relying on it.", options: { bold: true, breakLine: true } },
  { text: "Run the matching engine over a year of posted invoices and count the off-contract lines.", options: { breakLine: true } },
  { text: " ", options: { breakLine: true } },
  { text: "The AI is not the cost.", options: { bold: true, breakLine: true } },
  { text: "Granite on watsonx.ai: about $32 a year for this volume.", options: {} },
], { x: 9.3, y: 1.95, w: W - M - 9.6, h: 4.3, fontSize: 15, color: C.text1, margin: 0, valign: "top", isTextBox: true, objectName: id("value-notes") });
s.addNotes("Benchmarks behind the medium lines: APQC puts duplicate or erroneous payments at 0.8% of payments for top performers and 1.5% at the median. We claim only 20 to 40% of the gap our evaluation measured, because real errors are messier than planted ones. All inputs are on the Assumptions sheet of docs/03-roi-model.xlsx.");

// ------------------------------------------------------------------ 8. scenarios
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "The value" });
s.addText("Across scenarios the case holds, except in the one discovery exists to rule out", { placeholder: "title" });
const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 }, align: "right" } });
const cell = (t, o = {}) => ({ text: t, options: { align: "right", ...o } });
const red = { color: C.accent3, bold: true };
s.addTable([
  [{ text: "", options: { fill: { color: C.text2 } } }, hdr("Conservative"), hdr("Base"), hdr("Upside")],
  [{ text: "Annual benefit, excluding contract leakage" }, cell("$93K"), cell("$361K"), cell("$927K")],
  [{ text: "Annual benefit, total" }, cell("$309K"), cell("$879K"), cell("$1.83M")],
  [{ text: "One-time cost" }, cell("$260K"), cell("$210K"), cell("$175K")],
  [{ text: "Running cost a year (AI: $32)" }, cell("$62K"), cell("$49K"), cell("$41K")],
  [{ text: "3-year NPV, total", options: { bold: true } }, cell("$165K", { bold: true }), cell("$1.53M", { bold: true }), cell("$3.87M", { bold: true })],
  [{ text: "3-year NPV, excluding leakage", options: { bold: true } }, cell("($240K)", red), cell("$434K", { bold: true }), cell("$1.82M", { bold: true })],
  [{ text: "Payback, total" }, cell("34 months"), cell("5 months"), cell("2 months")],
  [{ text: "Payback, excluding leakage" }, cell("beyond 3 years", red), cell("15 months"), cell("3 months")],
], {
  x: M, y: 1.65, w: W - 2 * M, colW: [5.33, 2.4, 2.2, 2.2], fontSize: 16, color: C.text1, fontFace: THEME.bodyFontFace,
  rowH: 0.5, border: { type: "solid", pt: 0.75, color: HEX.lt2 }, fill: { color: C.background1 }, valign: "middle",
  objectName: id("scenarios"),
});
s.addText("Discount rate 10%. Scenarios differ only in the inputs on the Assumptions sheet of docs/03-roi-model.xlsx; every result is a live formula.",
  { x: M, y: 6.3, w: W - 2 * M, h: 0.45, fontSize: 11, italic: true, color: C.accent4, margin: 0, isTextBox: true, objectName: id("src") });
s.addNotes("The red cells are the reason to run discovery first. If Ridgeline turns out to have no off-contract billing and few erroneous payments, the handling-time saving alone does not justify the build for a 12-clerk team, and we would say so at Gate 1.");

// ------------------------------------------------------------------ 9. roadmap
sec("The plan");
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "The plan" });
s.addText("Nineteen weeks to all four plants, with two points where you can stop", { placeholder: "title" });
const phases = [
  ["Discover", "Weeks 1–3", "Size leakage and erroneous payments on a year of SAP history; time study.", 3],
  ["Build", "Weeks 4–9", "SAP connectivity, Ridgeline's rules and policy, security sign-off.", 6],
  ["Pilot", "Weeks 10–13", "One plant: two weeks in shadow mode, two weeks live.", 4],
  ["Roll out", "Weeks 14–19", "Three plants, write-back for supervisors, hypercare, handover.", 6],
];
const totalW = W - 2 * M, per = totalW / 19;
let px = M;
phases.forEach(([name, weeks, what, len], i) => {
  const w = per * len - 0.12;
  const fill = [C.accent5, C.text2, C.accent1, C.accent4][i];
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: px, y: 1.75, w, h: 0.75, rectRadius: 0.1, fill: { color: fill },
    line: { color: fill, width: 0 }, objectName: id("phase") });
  s.addText(name, { x: px + 0.15, y: 1.75, w: w - 0.3, h: 0.75, fontSize: 18, bold: true, color: C.background1,
    valign: "middle", margin: 0, isTextBox: true, objectName: id("phase-name") });
  s.addText(weeks, { x: px + 0.15, y: 2.65, w: w - 0.15, h: 0.35, fontSize: 14, bold: true, color: C.text2, margin: 0, isTextBox: true, objectName: id("phase-weeks") });
  s.addText(what, { x: px + 0.15, y: 3.05, w: w - 0.3, h: 1.3, fontSize: 14, color: C.text1, margin: 0, valign: "top", isTextBox: true, objectName: id("phase-what") });
  px += per * len;
});
[[3, "Gate 1: go or no-go on measured value"], [13, "Gate 2: rollout on pilot results"]].forEach(([wk, label]) => {
  const gx = M + per * wk - 0.06;  // in the gap between two phase bars
  s.addShape(pres.shapes.LINE, { x: gx, y: 1.55, w: 0, h: 3.05, line: { color: HEX.accent2, width: 2.5, dashType: "dash" }, objectName: id("gate") });
});
card(s, M, 4.75, (totalW - 0.3) / 2, 1.75);
card(s, M + (totalW + 0.3) / 2, 4.75, (totalW - 0.3) / 2, 1.75);
chip(s, "Gate 1", M + 0.3, 4.95, C.accent2, { textColor: C.text1, w: 1.1 });
s.addText("Proceed only if the conservative case, with measured inputs, pays back within three years.",
  { x: M + 0.3, y: 5.4, w: (totalW - 0.3) / 2 - 0.6, h: 0.9, fontSize: 15, color: C.text1, margin: 0, valign: "top", isTextBox: true, objectName: id("g1") });
chip(s, "Gate 2", M + (totalW + 0.3) / 2 + 0.3, 4.95, C.accent2, { textColor: C.text1, w: 1.1 });
s.addText("Recommendations agree with clerks on 90% of blocks, zero silent extraction errors, audit accepts the log.",
  { x: M + (totalW + 0.3) / 2 + 0.3, y: 5.4, w: (totalW - 0.3) / 2 - 0.6, h: 0.9, fontSize: 15, color: C.text1, margin: 0, valign: "top", isTextBox: true, objectName: id("g2") });
s.addNotes("Nothing is written back to SAP until roll-out, and then only for supervisors behind a feature flag. Shadow mode in the pilot is where we measure the copilot against Ridgeline's own clerks on Ridgeline's own invoices.");

// ------------------------------------------------------------------ 10. decision
sec("Decision");
s = pres.addSlide({ masterName: "DARK", sectionTitle: "Decision" });
s.addText("Today's decision: approve the three-week discovery", { placeholder: "title" });
s.addText("Read-only access to a year of SAP purchasing and invoice history. Three AP clerks for a one-week time study. The tolerance, release and payment-terms configuration as it stands. We return at Gate 1 with measured numbers and a go or no-go recommendation.",
  { placeholder: "body" });
s.addNotes("Close on the ask, which is small and reversible. Gate 1 is a real decision point: if the measured numbers do not support the build, the recommendation will be not to build, or to build only the contract and duplicate checks.");

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log(`wrote ${OUT}`);
})();
