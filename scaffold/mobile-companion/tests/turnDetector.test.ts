import { describe, expect, it, vi } from 'vitest';
import { OrganicTurnDetector } from '../src/voice/turnDetector';
import { routeUtterance } from '../src/voice/localConversational';
import { matchClosedGrammar } from '../src/voice/grammar';
import { WebRTCVoiceClient } from '../src/voice/webrtcVoiceClient';

describe('Closed Grammar & OrganicTurnDetector (anti-interruption)', () => {
  it('matches upstream STOP variants and separates pause_speech ("wait"/"hold on") from global STOP', () => {
    expect(matchClosedGrammar('stop talking')?.command).toBe('stop');
    expect(matchClosedGrammar('stop everything')?.command).toBe('stop');
    expect(matchClosedGrammar('um hey trollie please stop')?.command).toBe('stop');
    expect(matchClosedGrammar('wait')?.command).toBe('pause_speech');
    expect(matchClosedGrammar('hold on')?.command).toBe('pause_speech');

    const td = new OrganicTurnDetector();
    td.beginAssistantSpeech('Reading a long response aloud.');
    expect(td.evaluateTranscript('wait', 0, true).action).toBe('barge_in_pause');
    expect(td.evaluateTranscript('hold on', 0, true).action).toBe('barge_in_pause');
    expect(td.evaluateTranscript('please stop talking', 0, true).action).toBe('barge_in_stop');
  });

  it('waits patiently during mid-thought pauses instead of cutting the user off', () => {
    const td = new OrganicTurnDetector();
    const res = td.evaluateTranscript('I was thinking we should maybe look into', 950, false);
    expect(res.action).toBe('wait');
    expect(res.reason).toBe('thinking_pause_incomplete_clause');
    expect(res.recommendedWaitMs ?? 0).toBeGreaterThan(1000);
  });

  it('commits promptly once a complete thought settles past baseSilenceMs', () => {
    const td = new OrganicTurnDetector();
    const res = td.evaluateTranscript('Turn into a kraken.', 900, true);
    expect(res.action).toBe('commit');
  });

  it('suppresses backchannels while Trollie is speaking but yields on intentional barge-in', () => {
    const td = new OrganicTurnDetector();
    td.beginAssistantSpeech('I am checking the latest benchmarks on your PC right now.');

    expect(td.evaluateTranscript('uh-huh', 0, true).action).toBe('ignore_backchannel');
    expect(td.evaluateTranscript('actually check the shader branch instead', 0, true).action).toBe('barge_in_yield');
  });

  it('rejects self-echo while always honoring explicit STOP', () => {
    const td = new OrganicTurnDetector();
    td.beginAssistantSpeech('Sending that over to your PC workbench now');

    expect(td.evaluateTranscript('sending that over to your pc workbench', 0, true).action).toBe('ignore_echo');
    expect(td.evaluateTranscript('stop everything', 0, true).action).toBe('barge_in_stop');
  });

  it('gates raw acoustic barge-in when hardware AEC is unverified', () => {
    const td = new OrganicTurnDetector({ bargeInMinSpeechMs: 400, vadThreshold: 0.03 });
    td.beginAssistantSpeech('Hello there');
    for (let i = 0; i < 15; i++) {
      expect(td.feedAcousticFrame(0.09, 40, false)).toBe('none');
    }
    let yielded = false;
    for (let i = 0; i < 12; i++) {
      if (td.feedAcousticFrame(0.09, 40, true) === 'barge_in_yield') yielded = true;
    }
    expect(yielded).toBe(true);
  });

  it('accumulates multi-pause final chunks without losing words and re-arms on incomplete pause', async () => {
    vi.useFakeTimers();
    const committed: string[] = [];
    const client = new WebRTCVoiceClient({
      onStateChange: () => {},
      onTelemetry: () => {},
      onUserTurnCommitted: (t) => committed.push(t),
      onStopRequested: () => {},
      onRemoteVisualEvent: () => {},
      onWhisper: () => {},
    });
    // Mark active for local ingestion test
    (client as any).active = true;
    client.turnDetector.state = 'idle';

    // First half ends on an incomplete preposition ("the"), followed by a 1.1s thinking pause
    client.ingestLocalTranscriptChunk('I want you to look into the', '', Date.now());
    vi.advanceTimersByTime(1100);
    expect(committed).toHaveLength(0);

    // Second half arrives and finishes the thought
    client.ingestLocalTranscriptChunk('weather in Paris tomorrow.', '', Date.now());
    vi.advanceTimersByTime(950);
    expect(committed).toEqual(['I want you to look into the weather in Paris tomorrow.']);

    vi.useRealTimers();
  });

  it('fires STOP immediately even when preceded by accumulated speech chunks (Blocker #1)', () => {
    vi.useFakeTimers();
    const committed: string[] = [];
    let stops = 0;
    const client = new WebRTCVoiceClient({
      onStateChange: () => {},
      onTelemetry: () => {},
      onUserTurnCommitted: (t) => committed.push(t),
      onStopRequested: () => { stops++; },
      onRemoteVisualEvent: () => {},
      onWhisper: () => {},
    });
    (client as any).active = true;
    client.turnDetector.state = 'idle';

    client.ingestLocalTranscriptChunk('Delete the old builds folder on my PC', '', Date.now());
    client.ingestLocalTranscriptChunk('stop', '', Date.now() + 100);
    vi.advanceTimersByTime(3500);
    expect(stops).toBe(1);
    expect(committed).toHaveLength(0);

    // Also allow spoken "go ahead" / "approve" during approval prompt ONLY on final text,
    // and NEVER fire on interim unfinished text like "yes but not the photos" or "go ahead and reject it"
    client.setAwaitingApproval(true, 'task-A');
    client.turnDetector.beginAssistantSpeech('Your PC needs your go-ahead before running delete. Say approve or reject.');
    client.ingestLocalTranscriptChunk('', 'yes', Date.now() + 200);
    client.ingestLocalTranscriptChunk('', 'yes but not the photos', Date.now() + 250);
    expect(committed).toHaveLength(0);

    // Final explicit approval commits ONCE for task-A and does NOT double-fire
    client.ingestLocalTranscriptChunk('go ahead', '', Date.now() + 300);
    client.ingestLocalTranscriptChunk('go ahead', '', Date.now() + 350);
    expect(committed).toEqual(['go ahead']);

    // Growing single chunk ending in "stop" halts immediately
    client.setAwaitingApproval(false, null);
    client.ingestLocalTranscriptChunk('', 'delete the old builds folder on my PC stop', Date.now() + 400);
    expect(stops).toBe(2);

    vi.useRealTimers();
  });
});

describe('routeUtterance & R4 full voice-to-approval / STOP regression suite', () => {
  it('R4-1: never approves PC jobs on casual "yeah", interim "go ahead", or pre-announcement deferred words', () => {
    vi.useFakeTimers();
    // Router refuses casual "yeah"/"yes", accepts explicit "approve"/"go ahead"/"reject"
    expect(routeUtterance('yeah', true, true).route).not.toBe('approval_decision');
    expect(routeUtterance('yes', true, true).route).not.toBe('approval_decision');
    expect(routeUtterance('approve', true, true)).toMatchObject({ route: 'approval_decision', decision: 'approve' });
    expect(routeUtterance('go ahead', true, true)).toMatchObject({ route: 'approval_decision', decision: 'approve' });
    expect(routeUtterance('reject', true, true)).toMatchObject({ route: 'approval_decision', decision: 'reject' });

    // Full voice client -> router path: interim "go ahead" + pause + "and reject it" must NEVER approve
    const decisions: string[] = [];
    const client = new WebRTCVoiceClient({
      onStateChange: () => {},
      onTelemetry: () => {},
      onUserTurnCommitted: (t) => {
        const d = routeUtterance(t, true, true);
        if (d.route === 'approval_decision' && d.decision) decisions.push(d.decision);
      },
      onStopRequested: () => {},
      onRemoteVisualEvent: () => {},
      onWhisper: () => {},
    });
    (client as any).active = true;
    client.turnDetector.state = 'idle';

    // Pre-announcement "go ahead" followed by new approval prompt must NOT replay and approve!
    client.ingestLocalTranscriptChunk('go ahead', '', Date.now());
    client.setAwaitingApproval(true, 'task-new');
    vi.advanceTimersByTime(3000);
    expect(decisions).toEqual([]);

    // Interim "go ahead" + 1s pause + "and reject it" must NOT approve
    client.ingestLocalTranscriptChunk('', 'go ahead', Date.now());
    vi.advanceTimersByTime(1100);
    expect(decisions).toEqual([]);
    client.ingestLocalTranscriptChunk('go ahead and reject it', '', Date.now());
    vi.advanceTimersByTime(1100);
    expect(decisions).not.toContain('approve');

    // N1: Interim "hey trollie" -> approval prompt arrives -> final "stop" MUST fire STOP (never swallowed!)
    let n1Stops = 0;
    const n1Client = new WebRTCVoiceClient({
      onStateChange: () => {},
      onTelemetry: () => {},
      onUserTurnCommitted: () => {},
      onStopRequested: () => { n1Stops++; },
      onRemoteVisualEvent: () => {},
      onWhisper: () => {},
    });
    (n1Client as any).active = true;
    n1Client.turnDetector.state = 'idle';
    n1Client.ingestLocalTranscriptChunk('', 'hey trollie', Date.now());
    n1Client.setAwaitingApproval(true, 'task-n1');
    n1Client.ingestLocalTranscriptChunk('stop', '', Date.now() + 100);
    expect(n1Stops).toBe(1);

    // N3 (Phone): 1-word interim "approve" while Trollie is speaking -> new approval prompt -> final "approve" MUST NOT approve!
    const n3Decisions: string[] = [];
    const n3Client = new WebRTCVoiceClient({
      onStateChange: () => {},
      onTelemetry: () => {},
      onUserTurnCommitted: (t) => {
        const d = routeUtterance(t, true, true);
        if (d.route === 'approval_decision' && d.decision) n3Decisions.push(d.decision);
      },
      onStopRequested: () => {},
      onRemoteVisualEvent: () => {},
      onWhisper: () => {},
    });
    (n3Client as any).active = true;
    n3Client.turnDetector.beginAssistantSpeech('Talking about something else right now.');
    n3Client.ingestLocalTranscriptChunk('', 'approve', Date.now());
    n3Client.setAwaitingApproval(true, 'task-n3');
    n3Client.ingestLocalTranscriptChunk('approve', '', Date.now() + 200);
    vi.advanceTimersByTime(1500);
    expect(n3Decisions).toEqual([]);

    // Pre-announcement INTERIM "go ahead" finalized 300ms AFTER announcement must NOT approve (R5 Blocker 2)!
    client.setAwaitingApproval(false, null);
    client.ingestLocalTranscriptChunk('', 'go ahead', Date.now());
    client.setAwaitingApproval(true, 'task-new-2');
    client.ingestLocalTranscriptChunk('go ahead', '', Date.now() + 300);
    vi.advanceTimersByTime(2000);
    expect(decisions).toEqual([]);

    // R5 High (R4-5): Intentional barge-in while speaking MUST halt Trollie & NOT replay earlier deferred words
    const spokenCommits: string[] = [];
    const client2 = new WebRTCVoiceClient({
      onStateChange: () => {},
      onTelemetry: () => {},
      onUserTurnCommitted: (t) => spokenCommits.push(t),
      onStopRequested: () => {},
      onRemoteVisualEvent: () => {},
      onWhisper: () => {},
    });
    (client2 as any).active = true;
    client2.ingestLocalTranscriptChunk('research the latest', '', Date.now());
    client2.speakLocally('Here is a long explanation about something else.');
    expect(client2.turnDetector.state).toBe('speaking');
    // User barges in with a fresh 3-word command
    client2.ingestLocalTranscriptChunk('tell me a joke', '', Date.now() + 200);
    expect(client2.turnDetector.state).toBe('listening');
    vi.advanceTimersByTime(1500);
    expect(spokenCommits).toEqual(['tell me a joke']);
    expect(spokenCommits.join(' ')).not.toContain('research the latest');

    // R4-5: haltSpeakingNow and stop() clear all buffered/deferred text so old words never replay
    client.setAwaitingApproval(false, null);
    client.ingestLocalTranscriptChunk('delete old builds on my PC', '', Date.now());
    client.haltSpeakingNow(true);
    vi.advanceTimersByTime(5000);
    expect(decisions).toEqual([]);

    vi.useRealTimers();
  });

  it('R4-3 / R5 Blocker 3: catches mid-sentence & multi-clause STOPs while rejecting questions and negations', () => {
    for (const mustStop of [
      "don't do that, stop!",
      'delete the last one, stop',
      'do the research on cats stop',
      'please do stop',
      'please stop talking',
      "No, stop, don't delete that!",
      "Wait, stop, don't do that.",
      'No! Stop! Wait!',
      'no stop it',
      'wait stop that',
      'actually stop it',
      'no no stop it',
      'no wait stop it',
      'no please stop it',
      "that's wrong stop it",
      "don't do that stop it",
      'yeah stop it',
      'I said stop it',
      'no trollie stop it',
      'nope stop it',
      'shut up stop talking',
      'that is wrong stop it',
    ]) {
      expect(matchClosedGrammar(mustStop)?.command, mustStop).toBe('stop');
    }
    for (const mustNotStop of [
      "the build didn't stop",
      'how do I make it stop',
      'what time does the store stop',
      "I couldn't stop",
      "don't ever stop",
      'do you know when the rain will stop',
      "please don't stop talking",
      "don't stop it",
      'he told me to stop it',
    ]) {
      expect(matchClosedGrammar(mustNotStop)?.command, mustNotStop).not.toBe('stop');
    }
    expect(routeUtterance('wait', true, false).route).toBe('pause_speech');
    expect(routeUtterance('please stop talking', true, false).route).toBe('stop');
  });

  it('keeps shape shifts local and dispatches deep research / destructive PC tasks', () => {
    expect(routeUtterance('Transform into Zeus', true).route).toBe('local');
    const research = routeUtterance('Can you research the latest Pipecat smart turn benchmarks?', true);
    expect(research.route).toBe('pc_dispatch');
    expect(research.toolForm).toBe('lens');

    const risky = routeUtterance('Delete old draft folders on my PC', true);
    expect(risky.route).toBe('pc_dispatch');
    expect(risky.needsApproval).toBe(true);
  });
});
