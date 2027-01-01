import { matchClosedGrammar } from '../voice/grammar';

export type FastGateRoute =
  | 'false_positive_block'
  | 'stop'
  | 'pause_speech'
  | 'native_tool'
  | 'slot0_orchestrator'
  | 'slot1_heavy_worker'
  | 'pc_offload';

export interface TinyOnnxClassifier {
  readonly modelName: string;
  readonly modelSizeMb: number; // Must be <= 50 MB per Spec §4
  classify(text: string): { intent: FastGateRoute; confidence: number; toolName?: string };
}

export interface FastGateInput {
  text?: string;
  gesture?: 'poke' | 'long_press' | 'two_finger_tap' | 'shake' | null;
  requireWakeWord?: boolean;
  ambientNoiseRms?: number;
}

export interface FastGateDecision {
  route: FastGateRoute;
  wokeLlm: boolean;
  latencyMs: number;
  source: 'deterministic_rule' | 'gesture_reflex' | 'tiny_onnx_classifier';
  nativeTool?: { name: string; args: Record<string, string> };
  reason: string;
}

export const MAX_TINY_CLASSIFIER_MB = 50;

const WAKE_WORD_RE = /\b(?:hey\s+)?trollie\b/i;
const FALSE_POSITIVE_RE = /^(?:uh+|um+|hmm+|hm+|ah+|oh+|cough|noise|static|background|\.+|\s*)$/i;
const NATIVE_TIME_RE = /\b(?:what\s+time\s+is\s+it|current\s+time|tell\s+me\s+the\s+time)\b/i;
const NATIVE_TIMER_RE = /\b(?:set\s+(?:a\s+)?timer\s+for\s+(\d+\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)))\b/i;
// Require explicit morph verbs so casual speech ("I want to become a doctor") never triggers a morph!
const NATIVE_MORPH_RE = /\b(?:turn\s+into|transform\s+into|morph\s+into)\s+(?:a|an|the)?\s*([a-z0-9 -]{2,32})/i;
const NATIVE_FLASHLIGHT_RE = /\b(?:turn\s+(on|off)\s+(?:the\s+)?(?:flashlight|torch))\b/i;
const PC_HEAVY_RE = /\b(?:render\s+video|generate\s+video|train\s+lora|deep\s+research|search\s+my\s+pc|compile\s+repo|run\s+pytest)\b/i;
const SLOT1_REASONING_RE = /\b(?:write\s+(?:a\s+)?(?:function|script|code)|prove|solve\s+equation|refactor|analyze\s+architecture|compare\s+tradeoffs)\b/i;

/**
 * Layer 0: Fast Decision / Triage Gate (Sub-100ms "GEV / Leia" Layer, Spec §4).
 * Sits above all LLMs to classify intent, handle wake-word/gesture triggers, block false positives,
 * and dispatch simple native tools in 5-20ms without waking Slot 0 or Slot 1.
 */
export class FastDecisionGate {
  private readonly classifier: TinyOnnxClassifier | null;

  constructor(classifier: TinyOnnxClassifier | null = null) {
    if (classifier && classifier.modelSizeMb > MAX_TINY_CLASSIFIER_MB) {
      throw new Error(
        `Layer 0 classifier "${classifier.modelName}" is ${classifier.modelSizeMb} MB; Spec §4 caps it at <= ${MAX_TINY_CLASSIFIER_MB} MB.`,
      );
    }
    this.classifier = classifier;
  }

  public triage(input: FastGateInput): FastGateDecision {
    const t0 = typeof performance !== 'undefined' ? performance.now() : Date.now();
    const finish = (partial: Omit<FastGateDecision, 'latencyMs'>): FastGateDecision => ({
      ...partial,
      latencyMs: Math.max(0.01, (typeof performance !== 'undefined' ? performance.now() : Date.now()) - t0),
    });

    // 1. Hardware gesture reflex (zero LLM wake)
    if (input.gesture) {
      if (input.gesture === 'long_press' || input.gesture === 'two_finger_tap') {
        return finish({
          route: 'native_tool',
          wokeLlm: false,
          source: 'gesture_reflex',
          nativeTool: { name: 'open_radial_menu', args: { gesture: input.gesture } },
          reason: 'Gesture opened radial menu natively without waking an LLM.',
        });
      }
      if (input.gesture === 'poke') {
        return finish({
          route: 'native_tool',
          wokeLlm: false,
          source: 'gesture_reflex',
          nativeTool: { name: 'toggle_listening', args: {} },
          reason: 'Poke toggled listening reflexively.',
        });
      }
    }

    const raw = (input.text ?? '').trim();

    // 2. False-positive noise / filler gate
    if (!raw || FALSE_POSITIVE_RE.test(raw)) {
      return finish({
        route: 'false_positive_block',
        wokeLlm: false,
        source: 'deterministic_rule',
        reason: 'Blocked empty or filler/noise false positive.',
      });
    }

    // 3. Closed-grammar emergency STOP / pause always bypass wake-word lock
    const gm = matchClosedGrammar(raw);
    if (gm?.command === 'stop') {
      return finish({
        route: 'stop',
        wokeLlm: false,
        source: 'deterministic_rule',
        reason: 'Emergency STOP reflex matched via closed grammar.',
      });
    }
    if (gm?.command === 'pause_speech' || gm?.command === 'go_quiet') {
      return finish({
        route: 'pause_speech',
        wokeLlm: false,
        source: 'deterministic_rule',
        reason: 'Speech-only pause matched without waking LLM.',
      });
    }

    // 4. Wake-word gate when locked / ambient mode
    if (input.requireWakeWord && !WAKE_WORD_RE.test(raw)) {
      return finish({
        route: 'false_positive_block',
        wokeLlm: false,
        source: 'deterministic_rule',
        reason: 'Blocked ambient speech missing wake word ("Trollie").',
      });
    }

    const text = raw.replace(WAKE_WORD_RE, '').trim();

    // 5. Direct native tool routing (never wakes an LLM)
    if (NATIVE_TIME_RE.test(text)) {
      return finish({
        route: 'native_tool',
        wokeLlm: false,
        source: 'deterministic_rule',
        nativeTool: { name: 'clock_read_time', args: {} },
        reason: 'Routed clock query directly to native tool.',
      });
    }
    const timerMatch = text.match(NATIVE_TIMER_RE);
    if (timerMatch) {
      return finish({
        route: 'native_tool',
        wokeLlm: false,
        source: 'deterministic_rule',
        nativeTool: { name: 'clock_set_timer', args: { duration: timerMatch[1].trim() } },
        reason: 'Routed timer command directly to native tool.',
      });
    }
    const torchMatch = text.match(NATIVE_FLASHLIGHT_RE);
    if (torchMatch) {
      return finish({
        route: 'native_tool',
        wokeLlm: false,
        source: 'deterministic_rule',
        nativeTool: { name: 'device_flashlight', args: { state: torchMatch[1].toLowerCase() } },
        reason: 'Routed flashlight toggle directly to native tool.',
      });
    }
    const morphMatch = text.match(NATIVE_MORPH_RE);
    if (morphMatch) {
      return finish({
        route: 'native_tool',
        wokeLlm: false,
        source: 'deterministic_rule',
        nativeTool: { name: 'trollie_morph_shape', args: { target: morphMatch[1].trim() } },
        reason: 'Routed shape transformation directly to Trollie visual engine.',
      });
    }

    // 6. Heavy PC offload vs Slot 1 reasoning vs tiny ONNX classifier vs Slot 0 fast chat
    if (PC_HEAVY_RE.test(text)) {
      return finish({
        route: 'pc_offload',
        wokeLlm: false,
        source: 'deterministic_rule',
        reason: 'Heavy GPU / PC task routed directly to Home PC Offload Queue.',
      });
    }

    if (SLOT1_REASONING_RE.test(text)) {
      return finish({
        route: 'slot1_heavy_worker',
        wokeLlm: true,
        source: 'deterministic_rule',
        reason: 'Complex code/math/architecture request routed to Slot 1 Heavy Worker.',
      });
    }

    if (this.classifier) {
      const pred = this.classifier.classify(text);
      if (pred.confidence >= 0.72) {
        return finish({
          route: pred.intent,
          wokeLlm: pred.intent === 'slot0_orchestrator' || pred.intent === 'slot1_heavy_worker',
          source: 'tiny_onnx_classifier',
          nativeTool: pred.toolName ? { name: pred.toolName, args: { text } } : undefined,
          reason: `Classified by ${this.classifier.modelName} (${Math.round(pred.confidence * 100)}%).`,
        });
      }
    }

    return finish({
      route: 'slot0_orchestrator',
      wokeLlm: true,
      source: 'deterministic_rule',
      reason: 'Casual conversational turn routed to Slot 0 Pinned Orchestrator.',
    });
  }
}
