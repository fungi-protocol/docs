// Read a JSON list of TeX formulas on stdin and print a list of
// {"speech", "after"} objects, one per formula: its English reading, in
// ClearSpeak's words, for Kokoro, and the punctuation that ends it, which
// belongs to the sentence around it.
//
// readings.json holds, in "macros", the readings of symbols ClearSpeak names
// by their glyph and of the few commands KaTeX has and MathJax lacks that
// the book uses; a formula with any other command MathJax lacks fails. In
// "words", it holds fixes to ClearSpeak's words, which never touch text, as
// of \text, which is read as the page shows it. notation.json holds
// the commands the book defines, read here by their readings and displayed by
// mdbook-katex through book.py. The env var READINGS holds the readings a
// chapter declares for standard commands, as a JSON object; each must name a
// symbol that exists and is not in notation.json, and must convert.
//
// With --check, read no formulas and report each command in notation.json
// that:
// - has a name other than letters;
// - is not an object with a display and a reading, each a string on one
//   line;
// - redefines a standard command, of MathJax or of KaTeX;
// - fails, called with its arguments: its display in KaTeX, given the other
//   displays, or its reading in MathJax, given the standard commands and the
//   other readings. Only KaTeX converts a display, and speech converts only
//   readings;
// - has a reading that leaves out an argument its display takes.
const fs = require('fs');
const { mathjax } = require('mathjax-full/js/mathjax.js');
const { TeX } = require('mathjax-full/js/input/tex.js');
require('mathjax-full/js/input/tex/base/BaseConfiguration.js');
require('mathjax-full/js/input/tex/ams/AmsConfiguration.js');
require('mathjax-full/js/input/tex/newcommand/NewcommandConfiguration.js');
require('mathjax-full/js/input/tex/configmacros/ConfigMacrosConfiguration.js');
require('mathjax-full/js/input/tex/boldsymbol/BoldsymbolConfiguration.js');
require('mathjax-full/js/input/tex/cancel/CancelConfiguration.js');
require('mathjax-full/js/input/tex/mathtools/MathtoolsConfiguration.js');
require('mathjax-full/js/input/tex/color/ColorConfiguration.js');
require('mathjax-full/js/input/tex/mhchem/MhchemConfiguration.js');
require('mathjax-full/js/input/tex/textmacros/TextMacrosConfiguration.js');
const KaTeX = require('katex');
// mdbook-katex loads mhchem too.
require('katex/contrib/mhchem');
const { liteAdaptor } = require('mathjax-full/js/adaptors/liteAdaptor.js');
const { RegisterHTMLHandler } = require('mathjax-full/js/handlers/html.js');
const { SerializedMmlVisitor } = require('mathjax-full/js/core/MmlTree/SerializedMmlVisitor.js');
const { STATE } = require('mathjax-full/js/core/MathItem.js');
const sre = require('speech-rule-engine');
const readings = require('./readings.json');
const notation = process.env.NOTATION ? JSON.parse(fs.readFileSync(process.env.NOTATION, 'utf8')) : {};
const chapter = process.env.READINGS ? JSON.parse(process.env.READINGS) : {};

const packages = ['base', 'ams', 'newcommand', 'configmacros', 'boldsymbol', 'cancel', 'mathtools', 'color',
  'mhchem', 'textmacros'];
const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);

// A display's argument count, as KaTeX counts it (MacroExpander.js): the
// highest #k of #1, #2, ... in turn, a \# included, once ## is taken out.
function arity(display) {
  const body = display.replaceAll('##', '');
  let n = 0;
  while (body.includes(`#${n + 1}`)) n += 1;
  return n;
}

const words = readings.words.map(([re, to]) => [new RegExp(re, 'g'), to]);
const standard = readings.macros;

// Why an entry of notation.json is not notation, or null.
function malformed(name, entry) {
  // TeX reads a command's name as letters only.
  if (!/^[A-Za-z]+$/.test(name)) return `\\${name}: not a command name`;
  const { display, reading } = entry ?? {};
  if (typeof entry !== 'object' || typeof display !== 'string' || typeof reading !== 'string') {
    return `\\${name}: needs a display and a reading`;
  }
  // mdbook-katex reads one command per line.
  if (/[\r\n]/.test(display + reading)) return `\\${name}: needs a display and a reading on one line`;
  return null;
}
const mapping = typeof notation === 'object' && notation !== null && !Array.isArray(notation);
const malformations = mapping
  ? Object.entries(notation).map(([name, entry]) => malformed(name, entry)).filter(Boolean)
  : ['notation.json must map command names to entries'];
const entries = mapping ? Object.entries(notation).filter(([name, entry]) => !malformed(name, entry)) : [];

// The entries' readings as MathJax macros.
const declared = Object.fromEntries(entries.map(([name, { display, reading }]) => {
  const n = arity(display);
  return [name, n ? [reading, n] : reading];
}));

// The macros that formulas are read with.
const macros = { ...standard, ...chapter, ...declared };

function texDocument(macros) {
  return mathjax.document('', {
    InputJax: new TeX({
      packages,
      macros,
      // An unknown macro fails the build rather than being read as an error.
      formatError: (_, err) => { throw err; },
    }),
  });
}
const visitor = new SerializedMmlVisitor();
// Every conversion here, the narration's and the checks', stops at MathML.
const CONVERT = { display: false, end: STATE.CONVERT };

// The punctuation that may end a sentence, as a lone <mo> or <mtext>.
const PUNCTUATION = [',', '.', ';', ':'];

// The text of a token element, or null.
const tokenText = (node) => (node.childNodes.length === 1 && node.childNodes[0].isKind('text')
  ? node.childNodes[0].getText() : null);

// Whether a node reads as nothing: spacing, as \; and \quad, a space, as ~
// and \ , the empty delimiter of \right. or of \begin{cases}, and an empty
// group, as {}.
const blank = (node) => node.isKind('mspace')
  || (node.isKind('mtext') && !node.getText().trim())
  || (node.isKind('mo') && node.childNodes.every((c) => c.isKind('text') && c.getText() === ''))
  || ((node.isKind('mstyle') || node.isKind('TeXAtom') || node.isInferred) && node.childNodes.every(blank));

// Remove the punctuation that ends a row, looking past what reads as nothing
// and into the group, style or table that ends it, and return it. Each row
// of a table, as of aligned or cases, loses the punctuation that ends it, and
// that of the last row is returned. A number that ends in a full stop, as in
// "1.", keeps its digits.
function trailing(row) {
  let after = '';
  for (let i = row.childNodes.length - 1; i >= 0; i -= 1) {
    const node = row.childNodes[i];
    const text = tokenText(node);
    if (blank(node)) continue;
    if ((node.isKind('mo') || node.isKind('mtext')) && PUNCTUATION.includes(text)) {
      row.childNodes.splice(i, 1);
      after = text + after;
    } else if (node.isKind('mn') && text && text.length > 1 && text.endsWith('.')) {
      node.childNodes[0].setText(text.slice(0, -1));
      return `.${after}`;
    } else if (node.isKind('mtable')) {
      const ends = node.childNodes.map((tr) => {
        const cell = tr.childNodes[tr.childNodes.length - 1];
        return cell ? trailing(cell.childNodes[0]) : '';
      });
      return (ends[ends.length - 1] ?? '') + after;
    } else if (node.isKind('mstyle') || node.isKind('TeXAtom')) {
      return trailing(node.childNodes[0]) + after;
    } else if (node.isKind('mrow')) {
      return trailing(node) + after;
    } else {
      return after;
    }
  }
  return after;
}

// Text, as of \text, is read as the page shows it, as prose is, rather than
// by SRE, which reads it as math: a hyphen as "minus", an apostrophe as
// "prime", a one-letter word as a letter. So each run of text, as of
// \text{pre\textbf{fix}}, is held out of SRE as one private use character,
// which SRE leaves alone, without its font, and put back after.
const HELD = 0xE000;
const HOLDS = 0x1900;
function holdText(math) {
  const held = [];
  math.walkTree((node) => {
    const kids = node.childNodes ?? [];
    for (let i = 0; i < kids.length; i += 1) {
      let end = i;
      while (end < kids.length && kids[end].isKind('mtext')) end += 1;
      const run = kids.slice(i, end);
      const keep = run.find((mtext) => mtext.childNodes.length);
      if (!keep) continue;
      if (held.length === HOLDS) throw new Error('a formula holds more texts than there are private use characters');
      held.push(run.map((mtext) => mtext.getText()).join('').replaceAll('\u00A0', ' '));
      kids.splice(i, end - i, keep);
      keep.childNodes.splice(1);
      keep.childNodes[0].setText(String.fromCharCode(HELD + held.length - 1));
      delete keep.attributes.getAllAttributes().mathvariant;
    }
  });
  return held;
}

// speech with each text held out by holdText() put back. misaki, which
// turns text into phonemes for Kokoro, reads [x](/y/) as x said as y, which
// a text never means, as contrib/tts.py keeps it for the page's text.
const putBack = (speech, held) => [...speech]
  .map((c) => (c.charCodeAt(0) >= HELD && c.charCodeAt(0) < HELD + held.length
    ? ` ${held[c.charCodeAt(0) - HELD].replaceAll('](', '] (')} ` : c))
  .join('');

// The fonts ClearSpeak reads when it is told of them, as in "italic sid",
// which are left out: those of plain letters and words. A bold or script
// letter keeps its font, which often means something.
const UNREAD = ['normal', 'italic', 'sans-serif', 'monospace'];

// Return the formula's MathML, the punctuation that ends it, and its texts.
function mathml(doc, tex) {
  const math = doc.convert(tex, CONVERT);
  const after = trailing(math.childNodes[0]);
  const held = holdText(math);
  math.walkTree((node) => {
    const attributes = node.attributes.getAllAttributes();
    const variant = SerializedMmlVisitor.variants[attributes.mathvariant] ?? attributes.mathvariant;
    if (UNREAD.includes(variant)) delete attributes.mathvariant;
  });
  return { xml: visitor.visitTree(math), after, held };
}

// Return SSML as plain text. SRE marks every one-letter word as a character
// and leaves the words it adds, like the article in "neither a subset of",
// bare. Kokoro reads a lone "a" as the article, so the marked "a" and "A"
// get a marker that makes it say the letter.
function plain(ssml) {
  const out = [];
  const walk = (node) => {
    if (adaptor.kind(node) === '#text') {
      out.push(adaptor.value(node));
    } else if (adaptor.kind(node) === 'say-as') {
      const c = adaptor.textContent(node);
      out.push(c === 'a' || c === 'A' ? `[${c}](/\u02C8A/)` : c);
    } else {
      adaptor.childNodes(node).forEach(walk);
    }
  };
  walk(adaptor.body(adaptor.parse(ssml, 'text/html')));
  return out.join(' ').split(/\s+/).filter(Boolean).join(' ');
}

// The reading of a formula: ClearSpeak's words, fixed by `words`, with its
// texts put back.
function speak(doc, tex) {
  const { xml, after, held } = mathml(doc, tex);
  const said = words.reduce((s, [re, to]) => s.replace(re, to), plain(sre.toSpeech(xml)));
  return { speech: putBack(said, held).split(/\s+/).filter(Boolean).join(' '), after };
}

// The error f throws, or null.
function errorOf(f) {
  try {
    f();
    return null;
  } catch (err) {
    return err;
  }
}

// The error MathJax gives converting tex with macros, or null.
const mathJaxError = (macros, tex) => errorOf(() => texDocument(macros).convert(tex, CONVERT));

// The error KaTeX gives rendering tex with macros, or null.
const katexError = (macros, tex) => errorOf(() => katexHtml(macros, tex));

// The HTML KaTeX renders tex as, with macros. KaTeX's macros are named with
// their backslash, and \gdef adds to them, so each call gets its own.
const katexHtml = (macros, tex) => KaTeX.renderToString(tex, {
  throwOnError: true,
  output: 'html',
  macros: Object.fromEntries(Object.entries(macros).map(([name, display]) => [`\\${name}`, display])),
});

// The texts of a MathML tree.
function texts(math) {
  const out = [];
  math.walkTree((node) => { if (node.isToken) out.push(node.getText()); });
  return out.join('');
}

// Print one line per problem in notation.json and exit 1 if there is any.
// Each command is called with an argument that is a mark, as @1@, for each
// parameter of its display, so a display or reading that leaves one out
// lacks its mark.
function check() {
  const displays = Object.fromEntries(entries.map(([name, { display }]) => [name, display]));
  const problems = [...malformations];
  for (const [name, { display }] of entries) {
    // A command that exists may fail alone, as \frac does for its missing
    // arguments.
    if (mathJaxError(standard, `\\${name}`)?.id !== 'UndefinedControlSequence'
        || !katexError({}, `\\${name}`)?.message.includes('Undefined control sequence')) {
      problems.push(`\\${name} redefines a standard command`);
    }
    const marks = Array.from({ length: arity(display) }, (_, k) => `@${k + 1}@`);
    const call = `\\${name}${marks.map((m) => `{\\text{${m}}}`).join('')}`;
    for (const [part, shown] of [
      ['display', () => katexHtml(displays, call)],
      ['reading', () => texts(texDocument({ ...standard, ...declared })
        .convert(call, CONVERT))],
    ]) {
      try {
        const out = shown();
        marks.forEach((m, k) => {
          if (!out.includes(m)) problems.push(`\\${name}: the ${part} leaves out #${k + 1}`);
        });
      } catch (err) {
        problems.push(`\\${name}: the ${part}: ${err.message}`);
      }
    }
  }
  for (const problem of problems) console.error(problem);
  process.exit(problems.length ? 1 : 0);
}

// Print one line per problem in READINGS and exit 1 if there is any.
function checkReadings() {
  const problems = [];
  for (const [name, reading] of Object.entries(chapter)) {
    if (mapping && Object.hasOwn(notation, name)) {
      problems.push(`\\${name}: a command of notation.json`);
      continue;
    }
    // A symbol converts alone, as \frac, which takes arguments, does not.
    const alone = mathJaxError(standard, `\\${name}`);
    if (alone !== null) {
      problems.push(alone.id === 'UndefinedControlSequence'
        ? `\\${name}: no such command` : `\\${name}: not a symbol`);
      continue;
    }
    const err = mathJaxError(macros, reading);
    if (err !== null) problems.push(`\\${name}: the reading: ${err.message}`);
  }
  for (const problem of problems) console.error(problem);
  if (problems.length) process.exit(1);
}

if (process.argv[2] === '--check') check();
if (process.env.READINGS) checkReadings();

(async () => {
  if (malformations.length) throw new Error(malformations.join('\n'));
  const doc = texDocument(macros);
  await sre.setupEngine({
    locale: 'en', domain: 'clearspeak', modality: 'speech',
    style: 'Exponent_AfterPower:Matrix_Combinatoric', markup: 'ssml',
  });
  await sre.engineReady();
  let input = '';
  for await (const chunk of process.stdin) input += chunk;
  const out = JSON.parse(input).map((tex) => speak(doc, tex));
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { console.error(err.message); process.exit(1); });
