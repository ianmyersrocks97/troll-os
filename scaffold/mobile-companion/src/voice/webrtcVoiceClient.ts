import { OrganicTurnDetector, type VoiceLoopState } from './turnDetector';
import { speakNativeTTS, stopNativeTTS } from '../bridge/androidNativeBridge';
import type { ConversationPhase, VisualEngineMode } from '../engine/transformationDirector';
import type { PostShaderId } from '../engine/goo/sdfGooRenderer';

export interface DataChannelVisualEvent {
  type: 'visual' | 'transcript' | 'reply' | 'job_done' | 'telemetry' | 'stop';
  amplitude?: number;
  speaking?: boolean;
  phase?: ConversationPhase;
  engine?: VisualEngineMode;
  model3dId?: string;
  model3d_id?: string;
  form2dId?: string;
  form2d_id?: string;
  pantheonStyleId?: string;
  pantheon_style_id?: string;
  postShader?: PostShaderId;
  post_shader?: PostShaderId;
  mood?: string;
  text?: string;
  jobId?: string;
}

export interface VoiceClientCallbacks {
  onStateChange: (state: VoiceLoopState) => void;
  onTelemetry: (energy: number, speaking: boolean) => void;
  onUserTurnCommitted: (transcript: string) => void;
  onStopRequested: () => void;
  onRemoteVisualEvent: (event: DataChannelVisualEvent) => void;
  onWhisper: (text: string) => void;
}

interface MinimalSpeechRecognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((ev: any) => void) | null;
  onerror: ((ev: any) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
}

/**
 * Full-duplex WebRTC voice pipeline client with Pipecat SmallWebRTCTransport signaling
 * + 60Hz visual DataChannel + hardware AEC/NS/AGC + native Android TTS + clean fallback.
 */
export class WebRTCVoiceClient {
  public readonly turnDetector = new OrganicTurnDetector();
  private callbacks: VoiceClientCallbacks;
  private pc: RTCPeerConnection | null = null;
  private dataChannel: RTCDataChannel | null = null;
  private localStream: MediaStream | null = null;
  private remoteAudio: HTMLAudioElement | null = null;
  private audioCtx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private meterTimer: number | null = null;
  private localRecognition: MinimalSpeechRecognition | null = null;

  // Accumulated multi-pause utterance buffer so pausing mid-sentence never loses words
  private finalSegments: string[] = [];
  private deferredUserSegments: string[] = [];
  private latestInterim = '';
  private lastTranscriptAt = 0;
  private pauseFlushTimer: number | null = null;

  // Monotonic lifecycle fences
  private sessionId = 0;
  private speechGen = 0;
  private speechPulseTimer: number | null = null;
  private hardwareAecVerified = false;
  private awaitingApproval = false;
  private pendingApprovalTaskId: string | null = null;
  private lastDecidedApprovalTaskId: string | null = null;
  private utteranceInFlight = false;
  private suppressApprovalForInFlightUtterance = false;
  private stopSilenced = false;
  private mode: 'offline' | 'webrtc' | 'local_speech' = 'offline';
  private active = false;

  constructor(callbacks: VoiceClientCallbacks) {
    this.callbacks = callbacks;
  }

  public get transportMode(): 'offline' | 'webrtc' | 'local_speech' {
    return this.mode;
  }

  public get isActive(): boolean {
    return this.active;
  }

  public setHardwareAecVerified(verified: boolean): void {
    this.hardwareAecVerified = verified;
  }

  public setAwaitingApproval(pending: boolean, taskId?: string | null): void {
    const prevTask = this.pendingApprovalTaskId;
    this.awaitingApproval = pending;
    this.pendingApprovalTaskId = pending ? (taskId ?? '__pending__') : null;
    if (!pending) {
      this.lastDecidedApprovalTaskId = null;
      this.suppressApprovalForInFlightUtterance = false;
    } else if (this.pendingApprovalTaskId !== prevTask) {
      // N3: Suppress approval if ANY interim utterance (even a 1-word backchannel/ignored interim
      // while Trollie was speaking) started BEFORE this approval prompt arrived!
      this.suppressApprovalForInFlightUtterance = this.utteranceInFlight || Boolean(this.latestInterim);
      this.deferredUserSegments = [];
      this.clearTranscriptBuffer();
    }
  }

  public setStopLatched(latched: boolean): void {
    this.stopSilenced = latched;
    if (latched) {
      this.silenceLocallyOnly();
    }
  }

  public async start(pcOfferUrl?: string | null, authHeaders?: Record<string, string>): Promise<void> {
    if (this.active) return;
    this.active = true;
    const mySession = ++this.sessionId;

    if (pcOfferUrl && typeof RTCPeerConnection !== 'undefined') {
      try {
        await this.connectWebRTC(pcOfferUrl, authHeaders ?? {}, mySession);
        if (mySession !== this.sessionId || !this.active) {
          this.cleanupMediaAndPeer();
          return;
        }
        this.mode = 'webrtc';
        this.turnDetector.state = 'idle';
        this.callbacks.onStateChange('idle');
        return;
      } catch {
        // Always clean up any stream/AudioContext/interval acquired before falling back
        this.cleanupMediaAndPeer();
        if (mySession !== this.sessionId || !this.active) return;
      }
    }

    await this.startLocalVoiceLoop(mySession);
  }

  public stop(): void {
    this.sessionId++;
    this.active = false;
    this.mode = 'offline';
    if (this.pauseFlushTimer !== null) {
      clearTimeout(this.pauseFlushTimer);
      this.pauseFlushTimer = null;
    }
    this.finalSegments = [];
    this.deferredUserSegments = [];
    this.latestInterim = '';
    this.utteranceInFlight = false;
    this.suppressApprovalForInFlightUtterance = false;

    try {
      this.localRecognition?.stop();
    } catch {
      /* ignore */
    }
    this.localRecognition = null;

    this.cancelLocalSpeechOutput();
    this.cleanupMediaAndPeer();

    this.turnDetector.state = 'offline';
    this.callbacks.onTelemetry(0, false);
    this.callbacks.onStateChange('offline');
  }

  private cleanupMediaAndPeer(): void {
    if (this.meterTimer !== null) {
      clearInterval(this.meterTimer);
      this.meterTimer = null;
    }
    if (this.dataChannel) {
      try { this.dataChannel.close(); } catch { /* ignore */ }
      this.dataChannel = null;
    }
    if (this.pc) {
      try { this.pc.close(); } catch { /* ignore */ }
      this.pc = null;
    }
    if (this.localStream) {
      for (const track of this.localStream.getTracks()) track.stop();
      this.localStream = null;
    }
    if (this.audioCtx) {
      void this.audioCtx.close().catch(() => {});
      this.audioCtx = null;
      this.analyser = null;
    }
    if (this.remoteAudio) {
      this.remoteAudio.pause();
      this.remoteAudio.srcObject = null;
      this.remoteAudio = null;
    }
  }

  /** Silences local/remote TTS WITHOUT echoing a STOP control message back to the server (prevents STOP loops). */
  public silenceLocallyOnly(): void {
    this.stopSilenced = true;
    this.deferredUserSegments = [];
    this.clearTranscriptBuffer();
    this.cancelLocalSpeechOutput();
    if (this.remoteAudio) {
      this.remoteAudio.muted = true;
    }
    this.turnDetector.endAssistantSpeech();
    this.callbacks.onTelemetry(0, false);
  }

  public haltSpeakingNow(sendGlobalStop = false): void {
    if (sendGlobalStop) {
      this.stopSilenced = true;
    }
    // R4-5: Never let pre-barge-in or pre-STOP buffered speech replay later as commands
    this.deferredUserSegments = [];
    this.clearTranscriptBuffer();
    this.cancelLocalSpeechOutput();
    if (this.remoteAudio) {
      this.remoteAudio.muted = true;
    }
    this.turnDetector.endAssistantSpeech();
    this.callbacks.onTelemetry(0, false);
    if (this.dataChannel && this.dataChannel.readyState === 'open') {
      this.dataChannel.send(
        JSON.stringify({
          type: sendGlobalStop ? 'barge_in_stop' : 'barge_in_pause',
          ts: Date.now(),
        }),
      );
    }
  }

  public speakLocally(text: string): void {
    if (!text.trim()) return;
    // Preserve uncommitted user speech ONLY when not waiting for an approval decision
    const pendingParts = !this.awaitingApproval
      ? [...this.finalSegments, this.latestInterim].filter(Boolean)
      : [];
    if (pendingParts.length > 0) {
      this.deferredUserSegments.push(...pendingParts);
    }
    this.clearTranscriptBuffer();

    const myGen = ++this.speechGen;
    this.stopSilenced = false;
    this.clearSpeechPulse();
    this.callbacks.onWhisper(text);
    this.turnDetector.beginAssistantSpeech(text);
    this.callbacks.onStateChange('speaking');

    const finish = () => {
      if (myGen !== this.speechGen) return;
      this.clearSpeechPulse();
      this.turnDetector.endAssistantSpeech();
      this.callbacks.onTelemetry(0, false);
      if (this.active) this.callbacks.onStateChange('idle');
      // Restore preserved user words ONLY if no approval prompt or STOP intervened
      if (this.deferredUserSegments.length > 0 && this.active && !this.stopSilenced && !this.awaitingApproval) {
        this.finalSegments = [...this.deferredUserSegments, ...this.finalSegments];
        this.deferredUserSegments = [];
        this.lastTranscriptAt = Date.now();
        this.armPauseFlushTimer(this.turnDetector.config.baseSilenceMs);
      } else {
        this.deferredUserSegments = [];
      }
    };

    const startPulse = () => {
      this.clearSpeechPulse();
      this.speechPulseTimer = globalThis.setInterval(() => {
        if (myGen !== this.speechGen) {
          this.clearSpeechPulse();
          return;
        }
        this.callbacks.onTelemetry(0.25 + Math.random() * 0.45, true);
      }, 65) as unknown as number;
    };

    // Start mouth telemetry immediately for both native Android TTS and browser TTS
    startPulse();

    // 1. Prefer native Android TTS (Android WebView lacks window.speechSynthesis)
    void speakNativeTTS(text).then((handled) => {
      if (myGen !== this.speechGen) return;
      if (handled) {
        finish();
        return;
      }
      // 2. Browser SpeechSynthesis fallback
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text);
        utter.rate = 1.02;
        utter.pitch = 1.06;
        utter.onend = finish;
        utter.onerror = finish;
        window.speechSynthesis.speak(utter);
      } else {
        globalThis.setTimeout(finish, Math.min(4000, 900 + text.length * 35));
      }
    });
  }

  public sendDataChannelMessage(payload: Record<string, unknown>): boolean {
    if (!this.dataChannel || this.dataChannel.readyState !== 'open') return false;
    this.dataChannel.send(JSON.stringify(payload));
    return true;
  }

  private clearSpeechPulse(): void {
    if (this.speechPulseTimer !== null) {
      clearInterval(this.speechPulseTimer);
      this.speechPulseTimer = null;
    }
  }

  private cancelLocalSpeechOutput(): void {
    this.speechGen++;
    this.clearSpeechPulse();
    void stopNativeTTS();
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
  }

  private async acquireMicWithAEC(): Promise<MediaStream | null> {
    if (!navigator.mediaDevices?.getUserMedia) return null;
    return navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
        sampleRate: 16000,
      },
      video: false,
    });
  }

  private startAudioEnergyMeter(stream: MediaStream, mySession: number): void {
    if (this.meterTimer !== null) {
      clearInterval(this.meterTimer);
      this.meterTimer = null;
    }
    const AC = window.AudioContext || (window as any).webkitAudioContext;
    if (!AC) return;
    this.audioCtx = new AC();
    const src = this.audioCtx.createMediaStreamSource(stream);
    this.analyser = this.audioCtx.createAnalyser();
    this.analyser.fftSize = 512;
    src.connect(this.analyser);
    const buf = new Float32Array(this.analyser.fftSize);

    this.meterTimer = window.setInterval(() => {
      if (!this.analyser || !this.active || mySession !== this.sessionId) return;
      this.analyser.getFloatTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
      const rms = Math.sqrt(sum / buf.length);

      // Only allow raw acoustic barge-in when hardware AEC is verified or WebRTC AEC is active
      const allowAcousticBargeIn = this.mode === 'webrtc' || this.hardwareAecVerified;
      const acoustic = this.turnDetector.feedAcousticFrame(rms, 40, allowAcousticBargeIn);
      if (acoustic === 'barge_in_yield') {
        this.haltSpeakingNow(false);
        this.callbacks.onStateChange('listening');
      } else if (acoustic === 'speech_active') {
        this.callbacks.onTelemetry(Math.min(1, rms * 6.5), false);
        this.callbacks.onStateChange('listening');
      } else if (this.turnDetector.state === 'idle') {
        this.callbacks.onTelemetry(Math.min(0.25, rms * 3.0), false);
      }
    }, 40);
  }

  private waitForIceGathering(pc: RTCPeerConnection, timeoutMs = 2000): Promise<void> {
    if (pc.iceGatheringState === 'complete') return Promise.resolve();
    return new Promise((resolve) => {
      const done = () => {
        clearTimeout(timer);
        pc.removeEventListener('icegatheringstatechange', onChange);
        resolve();
      };
      const onChange = () => {
        if (pc.iceGatheringState === 'complete') done();
      };
      const timer = setTimeout(done, timeoutMs);
      pc.addEventListener('icegatheringstatechange', onChange);
    });
  }

  private async connectWebRTC(
    offerUrl: string,
    headers: Record<string, string>,
    mySession: number,
  ): Promise<void> {
    this.localStream = await this.acquireMicWithAEC();
    if (mySession !== this.sessionId || !this.active) throw new Error('Session aborted');
    if (!this.localStream) throw new Error('Microphone unavailable');
    this.startAudioEnergyMeter(this.localStream, mySession);

    const pc = new RTCPeerConnection({ iceServers: [] });
    this.pc = pc;
    for (const track of this.localStream.getAudioTracks()) {
      pc.addTrack(track, this.localStream);
    }

    const dc = pc.createDataChannel('trollie-visual', { ordered: true });
    this.dataChannel = dc;
    dc.onmessage = (ev) => {
      try {
        const msg = JSON.parse(String(ev.data)) as DataChannelVisualEvent;
        if (msg.type === 'telemetry') {
          if (this.stopSilenced) {
            if (this.remoteAudio) this.remoteAudio.muted = true;
            this.callbacks.onTelemetry(0, false);
            return;
          }
          if (this.remoteAudio && msg.speaking) this.remoteAudio.muted = false;
          this.callbacks.onTelemetry(msg.amplitude ?? 0, Boolean(msg.speaking));
        } else if (msg.type === 'stop') {
          this.silenceLocallyOnly();
          this.callbacks.onStopRequested();
        } else {
          this.callbacks.onRemoteVisualEvent(msg);
        }
      } catch {
        /* ignore malformed packet */
      }
    };

    pc.ontrack = (ev) => {
      if (!this.remoteAudio) {
        this.remoteAudio = new Audio();
        this.remoteAudio.autoplay = true;
      }
      this.remoteAudio.muted = false;
      this.remoteAudio.srcObject = ev.streams[0];
      void this.remoteAudio.play().catch(() => {});
    };

    const offer = await pc.createOffer({ offerToReceiveAudio: true });
    await pc.setLocalDescription(offer);
    await this.waitForIceGathering(pc, 2000);
    if (mySession !== this.sessionId || !this.active) throw new Error('Session aborted');

    const localDesc = pc.localDescription ?? offer;
    const res = await fetch(offerUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...headers },
      body: JSON.stringify({ sdp: localDesc.sdp, type: localDesc.type }),
    });
    if (!res.ok) throw new Error(`WebRTC signaling HTTP ${res.status}`);
    const answer = (await res.json()) as { sdp: string; type: RTCSdpType };
    if (mySession !== this.sessionId || !this.active) throw new Error('Session aborted');
    await pc.setRemoteDescription(new RTCSessionDescription(answer));
  }

  /** Helper exposed for unit testing multi-pause transcript accumulation & immediate chunk STOP detection. */
  public ingestLocalTranscriptChunk(finalChunk: string, interimChunk: string, nowMs = Date.now()): void {
    const cleanFinal = finalChunk.trim();
    const cleanInterim = interimChunk.trim();
    const newest = cleanFinal || cleanInterim;
    if (!newest) return;

    const isFinalOnly = Boolean(cleanFinal) && !cleanInterim;
    if (cleanInterim) {
      this.utteranceInFlight = true;
    } else if (isFinalOnly) {
      this.utteranceInFlight = false;
    }

    // N1: ALWAYS check emergency STOP and speech pause FIRST — NEVER let in-flight approval suppression swallow STOP!
    const preStopCheck = this.turnDetector.isStopCommand(newest);
    if (preStopCheck) {
      this.suppressApprovalForInFlightUtterance = false;
      this.utteranceInFlight = false;
      this.deferredUserSegments = [];
      this.clearTranscriptBuffer();
      this.haltSpeakingNow(true);
      this.callbacks.onStopRequested();
      return;
    }

    // N3: Suppress ONLY pre-prompt utterances from approving a newly announced job (never STOP!)
    let suppressApprovalThisChunk = false;
    if (this.suppressApprovalForInFlightUtterance) {
      suppressApprovalThisChunk = true;
      if (isFinalOnly) {
        this.suppressApprovalForInFlightUtterance = false;
        this.clearTranscriptBuffer();
        return;
      }
    }

    // 1. Check pause_speech / barge-in / pending-approval immediately on the newest chunk
    const canDecideApproval =
      this.awaitingApproval &&
      !suppressApprovalThisChunk &&
      isFinalOnly &&
      this.pendingApprovalTaskId !== null &&
      this.pendingApprovalTaskId !== this.lastDecidedApprovalTaskId;

    const chunkEval = this.turnDetector.evaluateTranscript(
      newest,
      0,
      isFinalOnly,
      nowMs,
      canDecideApproval,
    );
    if (chunkEval.action === 'barge_in_stop') {
      this.deferredUserSegments = [];
      this.clearTranscriptBuffer();
      this.haltSpeakingNow(true);
      this.callbacks.onStopRequested();
      return;
    }
    if (chunkEval.action === 'barge_in_pause') {
      this.clearTranscriptBuffer();
      this.haltSpeakingNow(false);
      this.callbacks.onStateChange('listening');
      return;
    }
    if (chunkEval.action === 'commit' && chunkEval.reason === 'explicit_approval_decision') {
      this.lastDecidedApprovalTaskId = this.pendingApprovalTaskId;
      this.clearTranscriptBuffer();
      this.haltSpeakingNow(false);
      this.callbacks.onUserTurnCommitted(cleanFinal);
      return;
    }
    // R5 High (R4-5): Handle intentional barge-in right here in Step 1!
    // Previously Step 1 mutated state speaking->listening without halting TTS or clearing old deferred words!
    if (chunkEval.action === 'barge_in_yield') {
      this.haltSpeakingNow(false);
      if (cleanFinal) this.finalSegments.push(cleanFinal);
      this.latestInterim = cleanInterim;
      this.lastTranscriptAt = nowMs;
      this.callbacks.onStateChange('listening');
      this.armPauseFlushTimer(this.turnDetector.config.baseSilenceMs);
      return;
    }
    if (chunkEval.action === 'ignore_echo' || chunkEval.action === 'ignore_backchannel') {
      return;
    }

    if (cleanFinal) {
      this.finalSegments.push(cleanFinal);
    }
    this.latestInterim = cleanInterim;
    const combined = [...this.finalSegments, this.latestInterim].filter(Boolean).join(' ').trim();
    if (!combined) return;

    this.lastTranscriptAt = nowMs;
    const evalRes = this.turnDetector.evaluateTranscript(
      combined,
      0,
      !this.latestInterim,
      nowMs,
      canDecideApproval,
    );

    if (evalRes.action === 'barge_in_stop') {
      this.deferredUserSegments = [];
      this.clearTranscriptBuffer();
      this.haltSpeakingNow(true);
      this.callbacks.onStopRequested();
      return;
    }
    if (evalRes.action === 'barge_in_pause') {
      this.clearTranscriptBuffer();
      this.haltSpeakingNow(false);
      this.callbacks.onStateChange('listening');
      return;
    }
    if (evalRes.action === 'commit' && evalRes.reason === 'explicit_approval_decision') {
      this.lastDecidedApprovalTaskId = this.pendingApprovalTaskId;
      this.clearTranscriptBuffer();
      this.haltSpeakingNow(false);
      this.callbacks.onUserTurnCommitted(combined);
      return;
    }
    if (evalRes.action === 'barge_in_yield') {
      this.haltSpeakingNow(false);
      this.armPauseFlushTimer(this.turnDetector.config.baseSilenceMs);
      return;
    }
    if (evalRes.action === 'ignore_echo' || evalRes.action === 'ignore_backchannel') {
      this.clearTranscriptBuffer();
      return;
    }

    const waitMs = evalRes.recommendedWaitMs ?? this.turnDetector.config.baseSilenceMs;
    this.armPauseFlushTimer(waitMs);
  }

  private clearTranscriptBuffer(): void {
    this.finalSegments = [];
    this.latestInterim = '';
    if (this.pauseFlushTimer !== null) {
      clearTimeout(this.pauseFlushTimer);
      this.pauseFlushTimer = null;
    }
  }

  private armPauseFlushTimer(waitMs: number): void {
    if (this.pauseFlushTimer !== null) clearTimeout(this.pauseFlushTimer);
    this.pauseFlushTimer = globalThis.setTimeout(() => {
      this.pauseFlushTimer = null;
      if (!this.active || this.stopSilenced) return;
      // R4-1: NEVER promote interim-only text into a final commit while awaiting an approval!
      const hasOnlyInterim = this.finalSegments.length === 0 && Boolean(this.latestInterim);
      if (this.awaitingApproval && Boolean(this.latestInterim)) {
        return;
      }
      const text = [...this.finalSegments, this.latestInterim].filter(Boolean).join(' ').trim();
      if (!text) return;
      const silenceMs = Date.now() - this.lastTranscriptAt;
      const isFinal = !hasOnlyInterim && !this.latestInterim;
      const check = this.turnDetector.evaluateTranscript(text, silenceMs, isFinal, Date.now(), this.awaitingApproval);
      if (check.action === 'commit') {
        if (check.reason === 'explicit_approval_decision') {
          this.lastDecidedApprovalTaskId = this.pendingApprovalTaskId;
        }
        this.clearTranscriptBuffer();
        this.callbacks.onUserTurnCommitted(text);
      } else if (check.action === 'wait') {
        const nextWait = Math.max(180, check.recommendedWaitMs ?? 400);
        this.armPauseFlushTimer(nextWait);
      }
    }, Math.max(200, waitMs)) as unknown as number;
  }

  private async startLocalVoiceLoop(mySession: number): Promise<void> {
    this.mode = 'local_speech';
    try {
      this.localStream = await this.acquireMicWithAEC();
      if (mySession !== this.sessionId || !this.active) {
        this.cleanupMediaAndPeer();
        return;
      }
      if (this.localStream) this.startAudioEnergyMeter(this.localStream, mySession);
    } catch {
      /* proceed with speech recognition if available */
    }

    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      this.turnDetector.state = 'idle';
      this.callbacks.onStateChange('idle');
      this.callbacks.onWhisper('Hands-free mic active (pair Home PC for full Pipecat voice).');
      return;
    }

    const rec: MinimalSpeechRecognition = new SR();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = 'en-US';
    this.localRecognition = rec;

    rec.onresult = (ev: any) => {
      if (mySession !== this.sessionId || !this.active) return;
      let interim = '';
      let finalChunk = '';
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const chunk = ev.results[i][0]?.transcript ?? '';
        if (ev.results[i].isFinal) finalChunk += ' ' + chunk;
        else interim += ' ' + chunk;
      }
      this.ingestLocalTranscriptChunk(finalChunk, interim);
    };

    rec.onerror = () => {
      /* let onend restart if still active */
    };
    rec.onend = () => {
      if (this.active && mySession === this.sessionId && this.mode === 'local_speech') {
        window.setTimeout(() => {
          try {
            if (this.active && mySession === this.sessionId) rec.start();
          } catch {
            /* ignore */
          }
        }, 300);
      }
    };

    try {
      rec.start();
      this.turnDetector.state = 'idle';
      this.callbacks.onStateChange('idle');
    } catch {
      this.callbacks.onStateChange('idle');
    }
  }
}
