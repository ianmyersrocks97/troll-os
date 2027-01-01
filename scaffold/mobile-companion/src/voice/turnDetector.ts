import { matchClosedGrammar, type ClosedCommand } from './grammar';

export type VoiceLoopState =
  | 'offline'
  | 'idle'
  | 'listening'
  | 'user_pausing'
  | 'thinking'
  | 'speaking'
  | 'stopped';

export interface TurnDetectorConfig {
  vadThreshold: number;           // RMS threshold (0..1)
  baseSilenceMs: number;          // Silence to end complete utterance
  thinkingPauseMs: number;        // Extended patience on incomplete thought
  bargeInMinSpeechMs: number;     // Sustained speech required to pause Trollie acoustically
  bargeInMinWords: number;        // Minimum non-filler words for transcript barge-in
  echoWindowMs: number;           // Window to reject Trollie's own TTS echo
  echoOverlapRatio: number;       // Token overlap threshold (matches barge_in.py 0.70)
}

export const DEFAULT_TURN_CONFIG: TurnDetectorConfig = {
  vadThreshold: 0.028,
  baseSilenceMs: 820,
  thinkingPauseMs: 2800,
  bargeInMinSpeechMs: 420,
  bargeInMinWords: 2,
  echoWindowMs: 3200,
  echoOverlapRatio: 0.7,
};

const BACKCHANNEL_RE = /^(?:uh[- ]?huh|mm[- ]?hmm|mhm|hmm+|yeah|yep|yup|ok(?:ay)?|right|sure|gotcha|cool|nice|ah+|oh+)[.!?,\s]*$/i;
const INCOMPLETE_END_RE =
  /(?:\b(?:um+|uh+|er+|hmm+|like|so|and|but|or|because|if|when|while|that|which|about|into|onto|over|under|through|without|to|for|with|from|the|a|an|my|your|let me think|hold on|wait)\s*$|[,;:-]\s*$)/i;

function tokenize(text: string): string[] {
  return text
    .toLowerCase()
    .replace(/\be mail\b/g, 'email')
    .replace(/[^a-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter(Boolean);
}

export interface TurnEvaluation {
  action:
    | 'wait'
    | 'commit'
    | 'ignore_backchannel'
    | 'ignore_echo'
    | 'barge_in_stop'
    | 'barge_in_pause'
    | 'barge_in_yield';
  command?: ClosedCommand;
  recommendedWaitMs?: number;
  reason: string;
}

/**
 * Client-side Organic Turn-Taking & Anti-Interruption Controller.
 * Uses upstream Troll OS closed-grammar rules for STOP vs speech-only pause ("wait"/"hold on").
 */
export class OrganicTurnDetector {
  public readonly config: TurnDetectorConfig;
  public state: VoiceLoopState = 'idle';

  private speechEnergyRunMs = 0;
  private silenceRunMs = 0;
  private recentSpoken: Array<{ tokens: Set<string>; endedAt: number | null }> = [];

  constructor(partial: Partial<TurnDetectorConfig> = {}) {
    this.config = { ...DEFAULT_TURN_CONFIG, ...partial };
  }

  public isStopCommand(text: string): boolean {
    return matchClosedGrammar(text)?.command === 'stop';
  }

  public isBackchannel(text: string): boolean {
    const t = text.trim();
    if (!t) return true;
    return BACKCHANNEL_RE.test(t);
  }

  public isIncompleteThought(text: string): boolean {
    const t = text.trim();
    if (!t) return true;
    if (/[.?!]$/.test(t) && !INCOMPLETE_END_RE.test(t.slice(0, -1))) return false;
    return INCOMPLETE_END_RE.test(t);
  }

  public beginAssistantSpeech(text: string, nowMs = Date.now()): void {
    this.state = 'speaking';
    this.speechEnergyRunMs = 0;
    const tokens = new Set(tokenize(text));
    if (tokens.size > 0) {
      this.recentSpoken.push({ tokens, endedAt: null });
    }
    this.pruneSpoken(nowMs);
  }

  public endAssistantSpeech(nowMs = Date.now()): void {
    for (const rec of this.recentSpoken) {
      if (rec.endedAt === null) rec.endedAt = nowMs;
    }
    if (this.state === 'speaking') {
      this.state = 'idle';
    }
    this.pruneSpoken(nowMs);
  }

  private pruneSpoken(nowMs: number): void {
    this.recentSpoken = this.recentSpoken.filter(
      (r) => r.endedAt === null || nowMs - r.endedAt <= this.config.echoWindowMs,
    );
  }

  public isSelfEcho(transcript: string, nowMs = Date.now()): boolean {
    if (this.isStopCommand(transcript)) return false;
    this.pruneSpoken(nowMs);
    const toks = tokenize(transcript);
    if (toks.length === 0) return false;
    const speakingNow = this.recentSpoken.some((r) => r.endedAt === null);
    if (!speakingNow && toks.length < 2) return false;

    for (const rec of this.recentSpoken) {
      let overlap = 0;
      for (const t of toks) {
        if (rec.tokens.has(t)) overlap++;
      }
      if (overlap / toks.length >= this.config.echoOverlapRatio) {
        return true;
      }
    }
    return false;
  }

  /**
   * Acoustic VAD frame check. When `allowAcousticBargeIn` is false (e.g. speakerphone
   * without verified AEC), avoids interrupting on raw noise and lets transcript checks decide.
   */
  public feedAcousticFrame(
    rms: number,
    frameMs: number,
    allowAcousticBargeIn = true,
  ): 'none' | 'speech_active' | 'barge_in_yield' | 'pause_reached' {
    const active = rms >= this.config.vadThreshold;
    if (this.state === 'speaking') {
      if (!allowAcousticBargeIn) return 'none';
      if (active) {
        this.speechEnergyRunMs += frameMs;
        if (this.speechEnergyRunMs >= this.config.bargeInMinSpeechMs) {
          this.speechEnergyRunMs = 0;
          this.state = 'listening';
          return 'barge_in_yield';
        }
      } else {
        this.speechEnergyRunMs = Math.max(0, this.speechEnergyRunMs - frameMs * 0.5);
      }
      return 'none';
    }

    if (active) {
      this.silenceRunMs = 0;
      this.state = 'listening';
      return 'speech_active';
    }

    if (this.state === 'listening' || this.state === 'user_pausing') {
      this.silenceRunMs += frameMs;
      if (this.silenceRunMs >= this.config.baseSilenceMs) {
        this.state = 'user_pausing';
        return 'pause_reached';
      }
    }
    return 'none';
  }

  public evaluateTranscript(
    transcript: string,
    silenceDurationMs: number,
    isFinal: boolean,
    nowMs = Date.now(),
    awaitingApproval = false,
  ): TurnEvaluation {
    const clean = transcript.trim();
    if (!clean) return { action: 'wait', reason: 'empty' };

    const gm = matchClosedGrammar(clean);

    // Explicit STOP always wins immediately with zero delay
    if (gm?.command === 'stop') {
      this.state = 'stopped';
      return { action: 'barge_in_stop', command: 'stop', reason: 'closed_grammar_stop' };
    }

    // While waiting for T2 approval, ONLY decide on FINAL text (never unfinished interim clauses like
    // "yes but not the photos" or "go ahead and reject it"), and require explicit approval phrases
    // ("approve"/"go ahead"/"confirm"/"do it") for yes while always accepting reject/no immediately.
    if (awaitingApproval && isFinal && (gm?.command === 'confirm_yes' || gm?.command === 'confirm_no')) {
      if (gm.command === 'confirm_no' || gm.explicitApproval) {
        if (this.state === 'speaking') {
          this.endAssistantSpeech(nowMs);
        }
        this.state = 'thinking';
        return { action: 'commit', command: gm.command, reason: 'explicit_approval_decision' };
      }
    }

    // Reject Trollie's own speaker output
    if (this.isSelfEcho(clean, nowMs)) {
      return { action: 'ignore_echo', reason: 'self_echo_overlap' };
    }

    // "wait" / "hold on" / "quiet" pause Trollie's speech ONLY (never latch global PC STOP!)
    if (gm?.command === 'pause_speech' || gm?.command === 'go_quiet') {
      if (this.state === 'speaking') {
        this.endAssistantSpeech(nowMs);
        this.state = 'listening';
      }
      return { action: 'barge_in_pause', command: gm.command, reason: 'speech_pause_only' };
    }

    // While Trollie is speaking: ignore brief backchannels; yield only on intentional multi-word barge-in
    if (this.state === 'speaking') {
      if (this.isBackchannel(clean)) {
        return { action: 'ignore_backchannel', reason: 'backchannel_while_speaking' };
      }
      const words = tokenize(clean);
      if (words.length >= this.config.bargeInMinWords) {
        this.state = 'listening';
        return { action: 'barge_in_yield', reason: 'intentional_user_barge_in' };
      }
      return { action: 'ignore_backchannel', reason: 'single_word_non_stop' };
    }

    // Natural thinking-pause detection: wait longer when user trails off mid-sentence
    const incomplete = this.isIncompleteThought(clean);
    const neededSilence = incomplete ? this.config.thinkingPauseMs : this.config.baseSilenceMs;

    if (!isFinal && silenceDurationMs < neededSilence) {
      this.state = 'user_pausing';
      return {
        action: 'wait',
        recommendedWaitMs: neededSilence - silenceDurationMs,
        reason: incomplete ? 'thinking_pause_incomplete_clause' : 'awaiting_turn_end',
      };
    }

    if (isFinal && incomplete && silenceDurationMs < this.config.thinkingPauseMs) {
      this.state = 'user_pausing';
      return {
        action: 'wait',
        recommendedWaitMs: this.config.thinkingPauseMs - silenceDurationMs,
        reason: 'semantic_incomplete_wait',
      };
    }

    this.state = 'thinking';
    return { action: 'commit', command: gm?.command, reason: 'turn_complete' };
  }
}
