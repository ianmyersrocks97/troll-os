import type { CartridgeManifest } from './cartridge';
import type { ModelSlotManager } from './modelSlotManager';

export interface DeterministicAuditFinding {
  kind: 'math_mismatch' | 'syntax_unbalanced_delimiters' | 'division_by_zero';
  detail: string;
  expected?: string;
  observed?: string;
}

export interface SpecialistAuditResult {
  passed: boolean;
  notes: string[];
  correctedOutput?: string;
}

export interface MicroVerifierReport {
  triggered: boolean;
  passed: boolean;
  unloadedSlot1ForRam: boolean;
  slot2Freed: boolean;
  deterministicFindings: DeterministicAuditFinding[];
  specialistNotes: string[];
  finalOutput: string;
}

const MATH_EQUATION_RE = /([(\s]*-?\d+(?:\.\d+)?[)\s]*(?:[+\-*/][(\s]*-?\d+(?:\.\d+)?[)\s]*)+)\s*=\s*(-?\d+(?:\.\d+)?)/g;
const CODE_BLOCK_RE = /```(?:[a-zA-Z0-9_-]*)\n([\s\S]*?)```/g;
const CRITICAL_LOGIC_RE = /\b(?:therefore|proof|invariant|theorem|complexity\s+O\(|sql\s+migration|chmod|rm\s+-rf)\b/i;

/**
 * Safe, zero-eval recursive-descent arithmetic evaluator (+, -, *, /, unary -, parentheses).
 * Never calls `eval()` or `new Function()`.
 */
export function evaluateSafeArithmetic(expr: string): number | null {
  const tokens = expr.match(/\d+(?:\.\d+)?|[+\-*/()]/g);
  if (!tokens) return null;
  if (tokens.join('') !== expr.replace(/\s+/g, '')) return null;

  let pos = 0;
  const peek = () => tokens[pos];
  const consume = () => tokens[pos++];

  function parseExpr(): number {
    let val = parseTerm();
    while (peek() === '+' || peek() === '-') {
      const op = consume();
      const rhs = parseTerm();
      val = op === '+' ? val + rhs : val - rhs;
    }
    return val;
  }

  function parseTerm(): number {
    let val = parseFactor();
    while (peek() === '*' || peek() === '/') {
      const op = consume();
      const rhs = parseFactor();
      if (op === '/') {
        if (rhs === 0) throw new Error('DIV_ZERO');
        val = val / rhs;
      } else {
        val = val * rhs;
      }
    }
    return val;
  }

  function parseFactor(): number {
    if (peek() === '-') {
      consume();
      return -parseFactor();
    }
    if (peek() === '+') {
      consume();
      return parseFactor();
    }
    if (peek() === '(') {
      consume();
      const inner = parseExpr();
      if (consume() !== ')') throw new Error('UNBALANCED');
      return inner;
    }
    const tok = consume();
    if (tok === undefined) throw new Error('EOF');
    const num = Number(tok);
    if (!Number.isFinite(num)) throw new Error('NAN');
    return num;
  }

  try {
    const result = parseExpr();
    if (pos !== tokens.length) return null;
    return Number.isFinite(result) ? result : null;
  } catch (err) {
    if ((err as Error).message === 'DIV_ZERO') return Number.NaN;
    return null;
  }
}

export function needsMicroVerification(slot1Output: string): boolean {
  MATH_EQUATION_RE.lastIndex = 0;
  CODE_BLOCK_RE.lastIndex = 0;
  return (
    MATH_EQUATION_RE.test(slot1Output) ||
    CODE_BLOCK_RE.test(slot1Output) ||
    CRITICAL_LOGIC_RE.test(slot1Output)
  );
}

export function runDeterministicAudit(slot1Output: string): DeterministicAuditFinding[] {
  const findings: DeterministicAuditFinding[] = [];

  // 1. Audit arithmetic claims safely without eval (respects decimal rounding & skips exponent '^')
  MATH_EQUATION_RE.lastIndex = 0;
  let m: RegExpExecArray | null;
  while ((m = MATH_EQUATION_RE.exec(slot1Output)) !== null) {
    if (m.index > 0 && slot1Output[m.index - 1] === '^') continue;
    const lhs = m[1].trim();
    const rhsRaw = m[2];
    const claimed = Number(rhsRaw);
    const decimals = rhsRaw.includes('.') ? rhsRaw.split('.')[1].length : 0;
    const tol = decimals > 0 ? Math.max(1e-6, 0.55 * Math.pow(10, -decimals)) : 1e-6;
    const actual = evaluateSafeArithmetic(lhs);
    if (actual !== null && Number.isNaN(actual)) {
      findings.push({
        kind: 'division_by_zero',
        detail: `Expression "${lhs}" divides by zero.`,
      });
    } else if (actual !== null && Math.abs(actual - claimed) > tol) {
      findings.push({
        kind: 'math_mismatch',
        detail: `Claimed "${lhs} = ${claimed}", deterministic evaluator computed ${actual}.`,
        expected: String(actual),
        observed: String(claimed),
      });
    }
  }

  // 2. Audit fenced code blocks for balanced delimiters (skipping strings and line/block comments)
  CODE_BLOCK_RE.lastIndex = 0;
  let cm: RegExpExecArray | null;
  while ((cm = CODE_BLOCK_RE.exec(slot1Output)) !== null) {
    const code = cm[1]
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .replace(/(^|[^:\\])\/\/.*$/gm, '$1')
      .replace(/#.*$/gm, '');
    const stack: string[] = [];
    const pairs: Record<string, string> = { ')': '(', ']': '[', '}': '{' };
    let inStr: string | null = null;
    let escaped = false;
    let unbalanced = false;

    for (let i = 0; i < code.length; i++) {
      const ch = code[i];
      if (inStr) {
        if (escaped) {
          escaped = false;
        } else if (ch === '\\') {
          escaped = true;
        } else if (ch === inStr) {
          inStr = null;
        }
        continue;
      }
      if (ch === '"' || ch === "'" || ch === '`') {
        inStr = ch;
        continue;
      }
      if (ch === '(' || ch === '[' || ch === '{') {
        stack.push(ch);
      } else if (ch === ')' || ch === ']' || ch === '}') {
        if (stack.pop() !== pairs[ch]) {
          unbalanced = true;
          break;
        }
      }
    }
    if (unbalanced || stack.length > 0) {
      findings.push({
        kind: 'syntax_unbalanced_delimiters',
        detail: 'Code block has unbalanced brackets/braces/parentheses.',
      });
    }
  }

  return findings;
}

/**
 * Slot 2 Micro-Verifier Handoff Loop (Spec §4):
 * - Detects complex math, code, or critical logic in Slot 1's output.
 * - Uses ModelSlotManager to pause/unload Slot 1 on low-RAM devices, loads Slot 2 specialist,
 *   runs deterministic local evaluator + independent specialist audit, and immediately frees Slot 2 RAM.
 */
export class MicroVerifierLoop {
  private readonly slots: ModelSlotManager;
  private readonly verifierCartridge: CartridgeManifest;

  constructor(slots: ModelSlotManager, verifierCartridge: CartridgeManifest) {
    this.slots = slots;
    this.verifierCartridge = verifierCartridge;
  }

  public async auditSlot1Output(
    slot1Output: string,
    runSpecialist: (
      output: string,
      deterministicFindings: DeterministicAuditFinding[],
      lockedCtx: number,
    ) => Promise<SpecialistAuditResult>,
  ): Promise<MicroVerifierReport> {
    if (!needsMicroVerification(slot1Output)) {
      return {
        triggered: false,
        passed: true,
        unloadedSlot1ForRam: false,
        slot2Freed: true,
        deterministicFindings: [],
        specialistNotes: [],
        finalOutput: slot1Output,
      };
    }

    const deterministicFindings = runDeterministicAudit(slot1Output);

    const { result, unloadedSlot1ForRam } = await this.slots.runWithMicroVerifier(
      this.verifierCartridge,
      async (lockedCtx) => runSpecialist(slot1Output, deterministicFindings, lockedCtx),
    );

    const passed = deterministicFindings.length === 0 && result.passed;
    return {
      triggered: true,
      passed,
      unloadedSlot1ForRam,
      slot2Freed: this.slots.snapshot().slot2 === null,
      deterministicFindings,
      specialistNotes: result.notes,
      finalOutput: !passed && result.correctedOutput ? result.correctedOutput : slot1Output,
    };
  }
}
