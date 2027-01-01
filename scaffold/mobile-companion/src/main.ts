import './styles.css';
import { TransformationDirector } from './engine/transformationDirector';
import { TrollieStage } from './engine/trollieStage';
import { RadialGestureMenu } from './engine/radialRing';
import { WebRTCVoiceClient } from './voice/webrtcVoiceClient';
import { routeUtterance } from './voice/localConversational';
import { HermesPCBridge } from './bridge/hermesBridge';
import { configureMobileHardwareAEC } from './bridge/androidNativeBridge';
import { detectBrowserRamTier } from './os/ramTier';
import { evaluatePwaGuardrails } from './os/pwaGuardrails';
import { ThermalHeadroomController } from './os/thermalAdapter';
import { FastDecisionGate } from './os/fastDecisionGate';
import { ShizukuTurboPolicy } from './os/shizukuPolicy';

const webglCanvas = document.getElementById('layer-webgl') as HTMLCanvasElement;
const bodyCanvas = document.getElementById('layer-body') as HTMLCanvasElement;
const rippleCanvas = document.getElementById('layer-ripple') as HTMLCanvasElement;
const haloEl = document.getElementById('voice-halo');
const captionEl = document.getElementById('whisper-caption');
const srStatusEl = document.getElementById('sr-status');
const radialEl = document.getElementById('radial-overlay') as HTMLElement;

let captionTimer: number | null = null;
function showWhisper(text: string, ms = 4200): void {
  if (srStatusEl) srStatusEl.textContent = text;
  if (!captionEl) return;
  captionEl.textContent = text;
  captionEl.classList.add('visible');
  if (captionTimer !== null) clearTimeout(captionTimer);
  captionTimer = window.setTimeout(() => captionEl.classList.remove('visible'), ms);
}

const director = new TransformationDirector();
const ramTier = detectBrowserRamTier();
const fastGate = new FastDecisionGate();
const thermalController = new ThermalHeadroomController();
const shizukuPolicy = new ShizukuTurboPolicy();
const pwaGuardrails = evaluatePwaGuardrails({
  userAgent: typeof navigator !== 'undefined' ? navigator.userAgent : '',
  hasWebGpu: typeof navigator !== 'undefined' && 'gpu' in navigator,
  isStandalonePwa: typeof window !== 'undefined' && window.matchMedia?.('(display-mode: standalone)').matches,
  persistedStorage: false,
  daysSinceLastActive: 0,
  deviceMemoryGb: ramTier.totalRamGb,
});

const stage = new TrollieStage(webglCanvas, bodyCanvas, rippleCanvas, haloEl, director, {
  onLongPressMenu: () => menu.open(),
  onPoke: () => {
    if (!voice.isActive) {
      void startHandsFreeVoice();
      showWhisper('Listening — talk naturally anytime. Long-press for shapes & PC pairing.');
    } else {
      showWhisper('I am listening! Tell me a shape to become, or ask anything.');
    }
  },
});

const bridge = new HermesPCBridge({
  onStatusChange: (status) => {
    if (status === 'connected') {
      showWhisper('Linked to your home PC.');
    } else if (status === 'stopped') {
      director.setPhase('stopped');
    } else if (status === 'stop_pending') {
      director.setPhase('stopped');
      showWhisper('STOP pending PC confirmation — will halt PC immediately on reconnect.');
    } else if (status === 'revoked') {
      showWhisper('PC pairing was revoked. Long-press to re-pair.');
    }
  },
  onJobUpdated: (job) => {
    const pending = bridge.pendingApprovalJob;
    voice.setAwaitingApproval(Boolean(pending), pending?.task_id ?? null);
    if (job.state === 'waiting_approval') {
      director.setPhase('awaiting_approval', { toolForm: job.tool_form });
      voice.speakLocally(`Your PC needs your go-ahead before running: ${job.text}. Say approve or reject.`);
    } else if (job.state === 'active') {
      director.setPhase('pc_working', { toolForm: job.tool_form });
    }
  },
  onJobCompleted: (job) => {
    const pending = bridge.pendingApprovalJob;
    voice.setAwaitingApproval(Boolean(pending), pending?.task_id ?? null);
    director.setPhase('celebrating');
    const summary = job.result_summary?.trim() || `Finished "${job.text}" on your home PC.`;
    voice.speakLocally(`By the way, your PC finished that: ${summary}`);
  },
  onJobFailed: (job) => {
    const pending = bridge.pendingApprovalJob;
    voice.setAwaitingApproval(Boolean(pending), pending?.task_id ?? null);
    director.setPhase('idle');
    const errText = job.result_summary?.trim() || `Task "${job.text}" could not finish on your PC.`;
    voice.speakLocally(`Heads up — ${errText}`);
  },
  onJobRejected: (text, reason) => {
    voice.speakLocally(`Your home PC couldn't run "${text}": ${reason}`);
  },
  onVisualEvent: (payload) => {
    director.applyRemoteCue(payload as any);
  },
  onStopLatched: (latched, confirmedOnPc) => {
    const pending = bridge.pendingApprovalJob;
    voice.setAwaitingApproval(Boolean(pending), pending?.task_id ?? null);
    voice.setStopLatched(latched);
    if (latched) {
      director.setPhase('stopped');
      showWhisper(
        !bridge.isPaired
          ? 'Voice stopped.'
          : confirmedOnPc
            ? 'STOPPED — voice and PC jobs halted. Clear STOP on PC to resume.'
            : 'STOP saved locally — waiting to confirm halt with your home PC.',
      );
    } else {
      director.setPhase('idle');
    }
  },
});

async function handleUserUtterance(text: string): Promise<void> {
  const pendingApproval = bridge.pendingApprovalJob;
  const decision = routeUtterance(
    text,
    bridge.connectionStatus === 'connected',
    Boolean(pendingApproval),
  );

  if (decision.route === 'stop') {
    await triggerStopAll();
    return;
  }

  if (decision.route === 'pause_speech') {
    voice.haltSpeakingNow(false);
    director.setPhase('listening');
    return;
  }

  if (decision.route === 'approval_decision' && pendingApproval && decision.decision) {
    voice.speakLocally(decision.spokenReply);
    try {
      await bridge.approveJob(pendingApproval.task_id, decision.decision, pendingApproval.revision);
    } catch (err) {
      showWhisper(`Approval failed: ${String((err as Error)?.message ?? err)}`);
    }
    return;
  }

  director.reactToUtterance(text);

  if (decision.route === 'pc_dispatch') {
    director.setPhase('researching', { toolForm: decision.toolForm });
    const res = await bridge.dispatchJob(decision.jobSummary || text, {
      toolForm: decision.toolForm,
      requiresApproval: decision.needsApproval,
    });
    if (res.rejected) {
      voice.speakLocally(`Your home PC couldn't take that right now: ${res.rejected}`);
    } else {
      voice.speakLocally(decision.spokenReply);
    }
    return;
  }

  director.setPhase('speaking');
  voice.speakLocally(decision.spokenReply);
}

const voice = new WebRTCVoiceClient({
  onStateChange: (state) => {
    if (state === 'listening' || state === 'user_pausing') {
      director.setPhase('listening');
    } else if (state === 'thinking') {
      director.setPhase('thinking');
    } else if (state === 'speaking') {
      director.setPhase('speaking');
    } else if (state === 'stopped') {
      director.setPhase('stopped');
    } else if (state === 'idle') {
      director.setPhase('idle');
    }
  },
  onTelemetry: (energy, speaking) => {
    stage.setVoiceTelemetry(energy, speaking);
  },
  onUserTurnCommitted: (transcript) => {
    void handleUserUtterance(transcript);
  },
  onStopRequested: () => {
    void triggerStopAll();
  },
  onRemoteVisualEvent: (ev) => {
    if (ev.type === 'visual') {
      director.applyRemoteCue(ev);
    } else if (ev.type === 'reply' && ev.text) {
      showWhisper(ev.text);
    } else if (ev.type === 'job_done' && ev.text) {
      director.setPhase('celebrating');
      showWhisper(ev.text);
    }
  },
  onWhisper: (text) => showWhisper(text),
});

async function startHandsFreeVoice(): Promise<void> {
  const aecOk = await configureMobileHardwareAEC(true);
  voice.setHardwareAecVerified(aecOk);
  await voice.start(bridge.getWebRTCOfferUrl(), bridge.getAuthHeaders());
}

async function triggerStopAll(): Promise<void> {
  voice.haltSpeakingNow(true);
  const { confirmedOnPc } = await bridge.triggerGlobalStop();
  director.setPhase('stopped');
  showWhisper(
    !bridge.isPaired
      ? 'Voice stopped.'
      : confirmedOnPc
        ? 'STOPPED — voice and home PC jobs halted.'
        : 'Voice stopped. Home PC unreachable — STOP will be delivered first on reconnect.',
  );
}

const menu = new RadialGestureMenu(radialEl, director, {
  onSendTextFallback: (text) => {
    void handleUserUtterance(text);
  },
  onPairBundle: async (raw) => {
    const msg = await bridge.pair(raw);
    showWhisper(msg);
    return msg;
  },
  onUnpair: async () => {
    await bridge.unpair();
    showWhisper('Unpaired from Home PC.');
  },
  onStopAll: triggerStopAll,
  onApprovePending: async (decision) => {
    const job = bridge.pendingApprovalJob;
    if (!job) return;
    await bridge.approveJob(job.task_id, decision, job.revision);
    showWhisper(decision === 'approve' ? 'Approved pending PC task.' : 'Rejected pending PC task.');
  },
  onResumeQueue: async () => {
    try {
      await bridge.resumeQueue();
      showWhisper('Resumed PC queue.');
    } catch (err) {
      showWhisper(String((err as Error)?.message ?? 'Clear STOP on your PC first.'));
    }
  },
  onToggleVoice: async () => {
    if (voice.isActive) {
      voice.stop();
      voice.setHardwareAecVerified(false);
      await configureMobileHardwareAEC(false);
      showWhisper('Voice paused. Tap Trollie anytime to resume.');
    } else {
      await startHandsFreeVoice();
      showWhisper('Hands-free voice active.');
    }
  },
  onSetTier: (tier) => stage.setManualTier(tier),
  getStatusSnapshot: () => {
    const gov = stage.getGovernorSnapshot();
    return {
      voiceState: voice.isActive ? voice.turnDetector.state : 'offline',
      bridgeStatus: bridge.connectionStatus,
      activeJobs: bridge.activeJobCount,
      gpuTier: gov.tier,
      avgFrameMs: gov.avgFrameMs,
      paired: bridge.isPaired,
      stopLatched: bridge.isStopLatched,
      pendingApprovalText: bridge.pendingApprovalJob?.text ?? null,
    };
  },
});

thermalController.subscribe((directive) => {
  stage.applyThermalDirective(directive);
  if (directive.offerPcOffload) {
    showWhisper('Device is warm — throttling local generation. Offload heavy tasks to your Home PC.');
  } else if (directive.pause3DAndDropTo2DCard) {
    showWhisper('Thermal Saver active — 2.5D/3D paused to preserve local inference clocks.');
  }
});

if (bridge.isPaired) {
  void bridge.connectStream();
}

stage.start();
showWhisper('Tap Trollie to talk hands-free · Long-press for 251 shapes & 13 styles', 4500);

(window as unknown as Record<string, unknown>).trollie = {
  director,
  stage,
  voice,
  bridge,
  menu,
  os: {
    ramTier,
    pwaGuardrails,
    fastGate,
    thermalController,
    shizukuPolicy,
  },
};
