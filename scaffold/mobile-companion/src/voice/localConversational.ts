import { matchClosedGrammar } from './grammar';

/**
 * Hybrid Local Conversational Router + Hermes-Style PC Offload Classifier.
 * - Uses upstream Troll OS closed-grammar matching so STOP vs pause_speech vs confirm_yes/no are unambiguous.
 * - Routes pending T2 approvals cleanly when spoken ("approve", "yes", "go ahead", "reject", "no").
 * - Dispatches research & PC tasks asynchronously while keeping Trollie naturally conversational.
 */

export interface ConversationalDecision {
  route: 'local' | 'pc_dispatch' | 'stop' | 'pause_speech' | 'approval_decision';
  decision?: 'approve' | 'reject';
  spokenReply: string;
  toolForm?: string;
  needsApproval?: boolean;
  jobSummary?: string;
}

const HEAVY_OR_PC_PATTERNS: Array<{ re: RegExp; toolForm: string; ack: string }> = [
  {
    re: /\b(research|look up|search the web|find out|deep dive|check online|compare prices|latest news|what happened|who won|weather in|stock price)\b/i,
    toolForm: 'lens',
    ack: 'Hmm, let me dig into that on your home PC while we keep talking. I will bring it up as soon as I have it.',
  },
  {
    re: /\b(code|repo|git|commit|build|compile|apk|test suite|refactor|debug|script|run on my pc|terminal)\b/i,
    toolForm: 'bench',
    ack: 'Sending that over to your PC workbench now. Keep chatting — I will let you know when the run finishes.',
  },
  {
    re: /\b(render|blender|video|export|3d model|mesh|comfy|generate image|upscale|photo|crop)\b/i,
    toolForm: 'anvil',
    ack: 'Handing the heavy lifting to your PC forge so your phone stays cool. I am still right here with you.',
  },
  {
    re: /\b(files?|folders?|backups?|archives?|drives?|obsidian|notes?|drafts?|pdfs?|docx|summary|summarize|spreadsheets?|ledgers?|emails?|delete|remove|on my pc)\b/i,
    toolForm: 'desk',
    ack: 'Got it — I have queued that on your home PC desk. Even if your phone goes to sleep, your PC will finish it.',
  },
  {
    re: /\b(music|song|audio|beat|podcast|spotify|mix)\b/i,
    toolForm: 'lyre',
    ack: 'Spinning that up on your home PC audio deck now.',
  },
];

const APPROVAL_RE = /\b(delete|remove|publish|ship|send|transfer|buy|purchase|wipe|overwrite)\b/i;

export function routeUtterance(
  text: string,
  pcConnected: boolean,
  hasPendingApproval = false,
): ConversationalDecision {
  const clean = text.trim();
  const gm = matchClosedGrammar(clean);

  if (gm?.command === 'stop') {
    return {
      route: 'stop',
      spokenReply: 'Stopping everything right now.',
    };
  }

  if (gm?.command === 'pause_speech' || gm?.command === 'go_quiet') {
    return {
      route: 'pause_speech',
      spokenReply: '',
    };
  }

  // R4-1: Require explicit approval phrases ("approve", "go ahead", "confirm", "do it") —
  // never let casual "yeah" / "yes" / "yep" approve a PC job; reject/no always accepted.
  if (
    hasPendingApproval &&
    (gm?.command === 'confirm_no' || (gm?.command === 'confirm_yes' && gm.explicitApproval))
  ) {
    const decision = gm.command === 'confirm_yes' ? 'approve' : 'reject';
    return {
      route: 'approval_decision',
      decision,
      spokenReply:
        decision === 'approve'
          ? 'Approved — sending your go-ahead to your home PC now.'
          : 'Rejected — cancelling that task on your home PC.',
    };
  }

  // Explicit shape/style play stays instant and local
  if (/\b(transform|morph|turn into|shape[- ]?shift|switch to|goo mode|wisp mode|style)\b/i.test(clean)) {
    return {
      route: 'local',
      spokenReply: 'Done! How does this form look?',
    };
  }

  // Check if this needs deep research or home PC tooling
  for (const rule of HEAVY_OR_PC_PATTERNS) {
    if (rule.re.test(clean)) {
      const needsApproval = APPROVAL_RE.test(clean);
      if (!pcConnected) {
        return {
          route: 'pc_dispatch',
          toolForm: rule.toolForm,
          needsApproval,
          jobSummary: clean,
          spokenReply:
            'Your home PC is not linked right now, so I will queue that request and send it the moment we reconnect.',
        };
      }
      return {
        route: 'pc_dispatch',
        toolForm: rule.toolForm,
        needsApproval,
        jobSummary: clean,
        spokenReply: needsApproval
          ? 'I sent that to your PC, and it is paused waiting for your go-ahead before making changes.'
          : rule.ack,
      };
    }
  }

  // Unknown factual question heuristic
  if (/\b(what is|who is|when did|how many|why does|can you check|do you know)\b/i.test(clean) && clean.length > 22) {
    return {
      route: 'pc_dispatch',
      toolForm: 'lens',
      needsApproval: false,
      jobSummary: clean,
      spokenReply: pcConnected
        ? 'Good question — I am checking that on your PC in the background so I do not guess. What else is on your mind?'
        : 'I want to verify that properly instead of guessing — pair me with your home PC and I will pull the real answer for you.',
    };
  }

  if (/\b(hi|hey|hello|yo|sup|good morning|good evening)\b/i.test(clean)) {
    return {
      route: 'local',
      spokenReply: 'Hey! I am right here — just talk naturally whenever you want, or tell me what shape to take.',
    };
  }
  if (/\b(how are you|what are you doing|you there)\b/i.test(clean)) {
    return {
      route: 'local',
      spokenReply: 'Floating, listening, and ready to shift whenever you need me. Want me to check anything on your PC?',
    };
  }
  if (/\b(thank|thanks|awesome|cool|nice)\b/i.test(clean)) {
    return {
      route: 'local',
      spokenReply: 'Anytime! Just keep talking — no buttons needed.',
    };
  }

  return {
    route: 'local',
    spokenReply: `I hear you — "${clean}". Want me to dig deeper into that on your home PC?`,
  };
}
