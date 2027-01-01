import { PANTHEON_ROOMS } from './upstream/pantheon-styles.mjs';
import { CATEGORIES } from './upstream/model3d-sampler.mjs';
import type { TransformationDirector, VisualEngineMode } from './transformationDirector';

export interface RadialRingActions {
  onSendTextFallback: (text: string) => void;
  onPairBundle: (bundleJson: string) => Promise<string>;
  onUnpair: () => Promise<void>;
  onStopAll: () => Promise<void>;
  onApprovePending: (decision: 'approve' | 'reject') => Promise<void>;
  onResumeQueue: () => Promise<void>;
  onToggleVoice: () => Promise<void>;
  onSetTier: (tier: 0 | 1 | 2 | null) => void;
  getStatusSnapshot: () => {
    voiceState: string;
    bridgeStatus: string;
    activeJobs: number;
    gpuTier: number;
    avgFrameMs: number;
    paired: boolean;
    stopLatched: boolean;
    pendingApprovalText: string | null;
  };
}

/**
 * Hidden-by-default transient gesture overlay (long-press or two-finger tap).
 * Keeps Trollie's main viewport 100% edge-to-edge with zero permanent chrome,
 * while still giving instant access to:
 * - All 251 3D morphs (by category + surprise), 40 2D forms, Goo SDF, and Wisp
 * - All 13 Pantheon visual styles
 * - Voice toggle, hidden text fallback, Hermes PC pairing, GPU tiering, and emergency STOP
 */
export class RadialGestureMenu {
  private overlay: HTMLElement;
  private director: TransformationDirector;
  private actions: RadialRingActions;
  private isOpen = false;

  constructor(overlay: HTMLElement, director: TransformationDirector, actions: RadialRingActions) {
    this.overlay = overlay;
    this.director = director;
    this.actions = actions;
    this.overlay.addEventListener('click', (e) => {
      if (e.target === this.overlay) this.close();
    });
  }

  public get openState(): boolean {
    return this.isOpen;
  }

  public open(): void {
    this.isOpen = true;
    this.render();
    this.overlay.hidden = false;
  }

  public close(): void {
    this.isOpen = false;
    this.overlay.hidden = true;
  }

  public toggle(): void {
    if (this.isOpen) this.close();
    else this.open();
  }

  private render(): void {
    const cue = this.director.current;
    const status = this.actions.getStatusSnapshot();
    const sheet = document.createElement('div');
    sheet.className = 'radial-sheet';

    // Header + status badges
    const header = document.createElement('div');
    header.className = 'radial-header';
    const title = document.createElement('div');
    title.className = 'radial-title';
    title.textContent = `Trollie · ${cue.model3dId ?? cue.form2dId ?? cue.engine}`;
    const closeBtn = document.createElement('button');
    closeBtn.className = 'chip-btn';
    closeBtn.textContent = 'Done';
    closeBtn.onclick = () => this.close();
    header.append(title, closeBtn);

    const badges = document.createElement('div');
    badges.className = 'radial-badges';
    const addBadge = (text: string, cls = '') => {
      const b = document.createElement('span');
      b.className = `badge ${cls}`.trim();
      b.textContent = text;
      badges.append(b);
    };
    addBadge(`Voice: ${status.voiceState}`);
    addBadge(`PC: ${status.bridgeStatus}`, status.paired ? '' : 'warn');
    if (status.activeJobs > 0) addBadge(`${status.activeJobs} PC job(s)`, 'warn');
    addBadge(`GPU Tier ${status.gpuTier} (${status.avgFrameMs}ms)`);

    // Quick Controls (Voice + Emergency STOP)
    const ctrlGrid = document.createElement('div');
    ctrlGrid.className = 'chip-grid';
    const voiceBtn = document.createElement('button');
    voiceBtn.className = 'chip-btn active';
    voiceBtn.textContent = status.voiceState === 'offline' ? 'Start Hands-Free Voice' : 'Toggle Mic / Voice';
    voiceBtn.onclick = async () => {
      await this.actions.onToggleVoice();
      this.render();
    };
    const stopBtn = document.createElement('button');
    stopBtn.className = 'chip-btn danger';
    stopBtn.textContent = 'EMERGENCY STOP';
    stopBtn.onclick = async () => {
      await this.actions.onStopAll();
      this.close();
    };
    ctrlGrid.append(voiceBtn, stopBtn);

    // Pending T2 Approval or STOP guidance card (only shown when relevant)
    const actionBanner = document.createElement('div');
    if (status.pendingApprovalText) {
      actionBanner.className = 'chip-grid';
      const apprBtn = document.createElement('button');
      apprBtn.className = 'chip-btn active';
      apprBtn.textContent = `Approve: ${status.pendingApprovalText.slice(0, 28)}`;
      apprBtn.onclick = async () => {
        await this.actions.onApprovePending('approve');
        this.render();
      };
      const rejBtn = document.createElement('button');
      rejBtn.className = 'chip-btn danger';
      rejBtn.textContent = 'Reject';
      rejBtn.onclick = async () => {
        await this.actions.onApprovePending('reject');
        this.render();
      };
      actionBanner.append(apprBtn, rejBtn);
    } else if (status.stopLatched) {
      actionBanner.style.fontSize = '11px';
      actionBanner.style.color = 'var(--danger)';
      actionBanner.textContent = 'STOP is latched. Clear STOP on your home PC first, then tap Resume Queue.';
      const resBtn = document.createElement('button');
      resBtn.className = 'chip-btn';
      resBtn.style.marginTop = '6px';
      resBtn.textContent = 'Resume Queue';
      resBtn.onclick = async () => {
        await this.actions.onResumeQueue();
        this.render();
      };
      actionBanner.append(document.createElement('br'), resBtn);
    }

    // Visual Engine Modes + GPU Tier Selector
    const engTitle = this.sectionTitle('Visual Engine & GPU Tier');
    const engGrid = document.createElement('div');
    engGrid.className = 'chip-grid';
    const engines: Array<[VisualEngineMode, string]> = [
      ['goo', 'SDF Goo (WebGL2)'],
      ['morph3d', `2.5D Morph (${this.director.modelCount} Models)`],
      ['form2d', `Next 2D Form (${this.director.form2dCount})`],
      ['wisp', 'Lit Wisp'],
      ['blob', 'Symbol Blob'],
    ];
    for (const [id, label] of engines) {
      const b = document.createElement('button');
      b.className = `chip-btn ${cue.engine === id ? 'active' : ''}`;
      b.textContent = label;
      b.onclick = () => {
        if (id === 'form2d') this.director.nextForm2D();
        else this.director.setEngineMode(id, { hold: true });
        this.render();
      };
      engGrid.append(b);
    }
    const tiers: Array<[0 | 1 | 2 | null, string]> = [
      [null, 'GPU: Auto'],
      [2, 'T2 Full'],
      [1, 'T1 Lean'],
      [0, 'T0 CPU'],
    ];
    for (const [t, label] of tiers) {
      const b = document.createElement('button');
      b.className = `chip-btn ${t !== null && status.gpuTier === t ? 'active' : ''}`;
      b.textContent = label;
      b.onclick = () => {
        this.actions.onSetTier(t);
        this.render();
      };
      engGrid.append(b);
    }

    // 251 3D Morph Categories
    const morphTitle = this.sectionTitle('3D Shape Transformations (251 Baked Models)');
    const morphGrid = document.createElement('div');
    morphGrid.className = 'chip-grid';
    const randBtn = document.createElement('button');
    randBtn.className = 'chip-btn';
    randBtn.textContent = 'Surprise Shape';
    randBtn.onclick = () => {
      this.director.morphRandomModel();
      this.render();
    };
    morphGrid.append(randBtn);
    for (const cat of CATEGORIES) {
      const b = document.createElement('button');
      b.className = 'chip-btn';
      b.textContent = cat[0].toUpperCase() + cat.slice(1);
      b.onclick = () => {
        this.director.morphNextModel(cat);
        this.render();
      };
      morphGrid.append(b);
    }

    // 13 Pantheon Visual Styles
    const styleTitle = this.sectionTitle('13 Pantheon Styles + Dual-Wave Ripple');
    const styleGrid = document.createElement('div');
    styleGrid.className = 'chip-grid';
    const defBtn = document.createElement('button');
    defBtn.className = `chip-btn ${cue.pantheonStyleId === 'default' ? 'active' : ''}`;
    defBtn.textContent = 'Default';
    defBtn.onclick = () => {
      this.director.setPantheonStyle('default');
      this.render();
    };
    styleGrid.append(defBtn);
    for (const room of PANTHEON_ROOMS) {
      const b = document.createElement('button');
      b.className = `chip-btn ${cue.pantheonStyleId === room.morphEntity.id ? 'active' : ''}`;
      b.textContent = `${room.roomCode} · ${room.morphEntity.name.split(' ')[0]}`;
      b.onclick = () => {
        this.director.setPantheonStyle(room.morphEntity.id, `menu:${room.roomCode}`);
        this.render();
      };
      styleGrid.append(b);
    }

    // Hidden Text Fallback
    const textTitle = this.sectionTitle('Hidden Text Fallback (Voice-First Primary)');
    const textRow = document.createElement('form');
    textRow.className = 'fallback-row';
    const textInput = document.createElement('input');
    textInput.placeholder = 'Ask Trollie or say "morph into kraken"...';
    const sendBtn = document.createElement('button');
    sendBtn.type = 'submit';
    sendBtn.className = 'chip-btn active';
    sendBtn.textContent = 'Send';
    textRow.onsubmit = (e) => {
      e.preventDefault();
      const val = textInput.value.trim();
      if (!val) return;
      this.actions.onSendTextFallback(val);
      textInput.value = '';
      this.close();
    };
    textRow.append(textInput, sendBtn);

    // Home PC Pairing (Hermes / Coordinator Ed25519 TLS)
    const pairTitle = this.sectionTitle('Home PC Bridge (LAN / Tailscale / HTTPS)');
    const pairRow = document.createElement('div');
    pairRow.className = 'fallback-row';
    const pairInput = document.createElement('input');
    pairInput.placeholder = 'Paste PC pairing JSON or https://tailscale-host:8843';
    const pairBtn = document.createElement('button');
    pairBtn.className = 'chip-btn';
    pairBtn.textContent = status.paired ? 'Re-Pair' : 'Pair PC';
    const pairMsg = document.createElement('div');
    pairMsg.style.fontSize = '11px';
    pairMsg.style.color = 'var(--dim)';
    pairBtn.onclick = async () => {
      try {
        pairMsg.textContent = await this.actions.onPairBundle(pairInput.value.trim());
        pairInput.value = '';
        this.render();
      } catch (err) {
        pairMsg.textContent = String((err as Error)?.message ?? err);
      }
    };
    pairRow.append(pairInput, pairBtn);
    if (status.paired) {
      const unpairBtn = document.createElement('button');
      unpairBtn.className = 'chip-btn danger';
      unpairBtn.textContent = 'Unpair';
      unpairBtn.onclick = async () => {
        await this.actions.onUnpair();
        this.render();
      };
      pairRow.append(unpairBtn);
    }

    sheet.append(
      header,
      badges,
      ctrlGrid,
      ...(actionBanner.childNodes.length ? [actionBanner] : []),
      engTitle,
      engGrid,
      morphTitle,
      morphGrid,
      styleTitle,
      styleGrid,
      textTitle,
      textRow,
      pairTitle,
      pairRow,
      pairMsg,
    );

    this.overlay.replaceChildren(sheet);
  }

  private sectionTitle(text: string): HTMLElement {
    const el = document.createElement('div');
    el.className = 'radial-section-title';
    el.textContent = text;
    return el;
  }
}
