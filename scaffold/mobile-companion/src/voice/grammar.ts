/**
 * Deterministic closed-grammar matcher ported from Troll OS `scaffold/voice/grammar.py`.
 * Zero model calls; handles filler stripping, polite prefixes, and mid-sentence STOP,
 * while strictly separating global STOP from speech-only pauses ("wait", "hold on").
 */

export type ClosedCommand =
  | 'stop'
  | 'pause_speech'
  | 'confirm_yes'
  | 'confirm_no'
  | 'go_quiet'
  | 'speak_again'
  | 'mic_off'
  | 'sleep'
  | 'wake';

const COMMANDS: Record<ClosedCommand, readonly string[]> = {
  stop: [
    'stop',
    'do stop',
    'stop it',
    'stop that',
    'stop talking',
    'stop now',
    'halt',
    'stop speaking',
    'stop everything',
    'emergency stop',
  ],
  pause_speech: [
    'wait',
    'wait a second',
    'wait a sec',
    'hold on',
    'hang on',
    'one second',
    'pause',
  ],
  confirm_yes: [
    'yes',
    'yeah',
    'yep',
    'yup',
    'confirm',
    'confirmed',
    'approve',
    'approved',
    'do it',
    'go ahead',
    'yes do it',
    'affirmative',
  ],
  confirm_no: [
    'no',
    'nope',
    'cancel',
    'reject',
    'rejected',
    'dont',
    'do not',
    'never mind',
    'nevermind',
    'dont do it',
    'negative',
  ],
  go_quiet: ['go quiet', 'go quiet mode', 'quiet mode', 'quiet', 'hush', 'speech off'],
  speak_again: ['speak again', 'you can speak again', 'speech on', 'speak up again'],
  mic_off: ['mic off', 'microphone off', 'turn off the mic', 'mute the mic', 'mute mic'],
  sleep: ['sleep', 'go to sleep', 'sleep mode'],
  wake: ['wake', 'wake up'],
};

const PHRASE_INDEX = new Map<string, ClosedCommand>();
for (const [cmd, phrases] of Object.entries(COMMANDS) as Array<[ClosedCommand, readonly string[]]>) {
  for (const ph of phrases) PHRASE_INDEX.set(ph, cmd);
}

const FILLER = new Set([
  'um', 'uh', 'uhh', 'umm', 'erm', 'hmm', 'please', 'okay', 'ok', 'hey',
  'genie', 'trollie', 'troll', 'so', 'well', 'just', 'kindly', 'like',
  'right', 'alright', 'thanks',
]);

const LEAD_RE =
  /^(?:(?:can|could|would|will) you|i want you to|id like you to|i would like you to|lets|let us|go ahead and)\s+/i;

const STOP_WORDS = new Set(['stop', 'halt']);

export function normalizeGrammarText(text: string): string {
  return (text || '')
    .replace(/’/g, "'")
    .replace(/'/g, '')
    .replace(/[^A-Za-z0-9 ]+/g, ' ')
    .trim()
    .replace(/\s+/g, ' ');
}

function trimFillers(words: string[]): string[] {
  let lo = 0;
  let hi = words.length;
  while (lo < hi && FILLER.has(words[lo].toLowerCase())) lo++;
  while (hi > lo && FILLER.has(words[hi - 1].toLowerCase())) hi--;
  return words.slice(lo, hi);
}

function candidates(clean: string): string[] {
  const seen: string[] = [];
  const add = (s: string) => {
    const trimmed = trimFillers(s.split(' ').filter(Boolean)).join(' ');
    if (trimmed && !seen.includes(trimmed)) seen.push(trimmed);
  };
  add(clean);
  const core = trimFillers(clean.split(' ').filter(Boolean)).join(' ');
  add(core.replace(LEAD_RE, ''));
  for (const s of [...seen]) {
    if (s.toLowerCase().endsWith(' now') && !s.toLowerCase().endsWith('not now')) {
      add(s.slice(0, -4));
    }
  }
  return seen;
}

export const EXPLICIT_APPROVAL_PHRASES = new Set([
  'confirm',
  'confirmed',
  'approve',
  'approved',
  'do it',
  'go ahead',
  'yes do it',
  'affirmative',
]);

const TRAILING_STOP_PREV_BLOCKLIST = new Set([
  'dont', 'didnt', 'doesnt', 'not', 'never', 'cant', 'wont', 'couldnt', 'shouldnt', 'wouldnt',
  'ever', 'will', 'might', 'may', 'must', 'to', 'probably',
  'bus', 'pit', 'non', 'full', 'door', 'truck', 'train', 'rest',
  'store', 'shop', 'next', 'last', 'first', 'pitstop', 'back', 'short',
]);

const QUESTION_LEAD_WORDS = new Set([
  'what', 'how', 'when', 'where', 'why', 'who', 'did', 'does',
  'is', 'are', 'will', 'would', 'can', 'could', 'should',
]);

const QUESTION_OR_NEGATION_LEAD_RE = /^(?:do you know|did you|does anyone|have you|i couldnt|i cant|i wont|dont ever)\b/i;
// N8: Strip repeated unpunctuated lead-ins without matching negated or reported speech ("please don't stop talking", "he told me to stop it")
const STOP_PREFIX_RE =
  /^(?:(?:no|nope|yeah|yep|wait|hold on|hang on|hey|oh|actually|please|trollie|genie|i said|shut up|thats wrong|that is wrong|dont do that|do not do that|cancel that)\s+)+/i;

export interface GrammarMatch {
  command: ClosedCommand;
  matchedText: string;
  explicitApproval?: boolean;
}

export function matchClosedGrammar(text: string): GrammarMatch | null {
  const raw = text || '';
  const clean = normalizeGrammarText(raw);
  if (!clean) return null;

  // 1. R5 Blocker 3 (R4-3): Check EVERY punctuation-separated clause (not just the last!)
  //    so "No, stop, don't delete that!", "Wait, stop, don't do that.", and "No! Stop! Wait!" all halt immediately.
  const clauses = raw
    .split(/[,;.!?—–]+/)
    .map((c) => normalizeGrammarText(c))
    .filter(Boolean);
  if (clauses.length > 1) {
    for (const clause of clauses) {
      for (const cand of candidates(clause)) {
        if (PHRASE_INDEX.get(cand.toLowerCase()) === 'stop') {
          return { command: 'stop', matchedText: clean };
        }
      }
    }
  }

  const cands = candidates(clean);
  for (const cand of cands) {
    const low = cand.toLowerCase();
    const cmd = PHRASE_INDEX.get(low);
    if (cmd) {
      return {
        command: cmd,
        matchedText: clean,
        explicitApproval: cmd === 'confirm_yes' ? EXPLICIT_APPROVAL_PHRASES.has(low) : undefined,
      };
    }
    // Handle unpunctuated leading prefixes ("actually stop it", "no no stop it", "no wait stop it", "that's wrong stop it", "don't do that stop it")
    // without catching negated phrases like "please don't stop talking" or "he told me to stop it".
    const stripped = low.replace(STOP_PREFIX_RE, '');
    if (stripped !== low) {
      if (PHRASE_INDEX.get(stripped) === 'stop' || STOP_WORDS.has(stripped.split(' ')[0])) {
        return { command: 'stop', matchedText: clean };
      }
    }
  }

  // 2. Charter §3.3: leading "stop ..." or imperative trailing "... stop"
  //    while blocking questions ("do you know when the rain will stop", "how do I make it stop")
  //    and negations ("I couldn't stop", "don't ever stop", "the build didn't stop").
  for (const cand of cands) {
    const low = cand.toLowerCase();
    const toks = low.split(' ').filter(Boolean);
    if (toks.length === 0) continue;
    if (STOP_WORDS.has(toks[0])) {
      return { command: 'stop', matchedText: clean };
    }
    if (STOP_WORDS.has(toks[toks.length - 1])) {
      const prev = toks.length >= 2 ? toks[toks.length - 2] : '';
      if (
        !QUESTION_LEAD_WORDS.has(toks[0]) &&
        !QUESTION_OR_NEGATION_LEAD_RE.test(low) &&
        !TRAILING_STOP_PREV_BLOCKLIST.has(prev)
      ) {
        return { command: 'stop', matchedText: clean };
      }
    }
  }

  return null;
}
