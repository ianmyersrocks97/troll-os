"""Synchronous direct harness. The caller owns admission, attempts and verdicts."""
import datetime as dt
import math
import re


def _validate_completion(result, logs):
    # Accept only the owned_run result, never a provider's identity, usage or verdict.
    fields = {'exit_code', 'stop_reason', 'elapsed_seconds', 'tree_control', *logs}
    if (not isinstance(result, dict) or set(result) != fields
            or type(result['exit_code']) is not int
            or not isinstance(result['tree_control'], str)
            or not math.isfinite(result['elapsed_seconds']) or result['elapsed_seconds'] < 0):
        raise ValueError('invalid process completion')
    for stream, path in logs.items():
        artifact = result[stream]
        if (set(artifact) != {'path', 'bytes', 'sha256'} or artifact['path'] != str(path)
                or artifact['bytes'] != path.stat().st_size
                or not re.fullmatch('[0-9a-f]{64}', artifact['sha256'])):
            raise ValueError('invalid process artifact')


def direct_step(process, *, work_id, attempt_id, role, executor, lane, argv, cwd,
                environment, prompt, raw, seconds, guard):
    """Single submission after the runner's durable start. Never retry uncertain effects."""
    if role not in ('builder', 'verifier') or not re.fullmatch('[0-9a-f]{32}', attempt_id):
        raise ValueError('invalid step identity')
    if (executor.get('class') != 'A' or not executor.get('enabled', True)
            or not executor.get('stdin') or argv[0] != executor['cmd'][0]):
        raise PermissionError('executor mismatch')
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError('invalid process budget')
    run_id = f'{attempt_id}-{role}'
    attrs = f'work_id={work_id},lane={lane},executor.class=A,hive.run_id={run_id}'
    if environment.get('OTEL_RESOURCE_ATTRIBUTES') != attrs:
        raise ValueError('step telemetry identity mismatch')
    logs = {'stdout': raw / f'{work_id}-{run_id}.jsonl', 'stderr': raw / f'{work_id}-{run_id}.stderr'}
    events = []

    def emit(kind, state, **details):
        seq = len(events) + 1
        events.append(dict(work_id=work_id, attempt_id=attempt_id, run_id=run_id,
                           event_id=f'{run_id}-{seq}', sequence=seq, event=kind, state=state,
                           utc=dt.datetime.now(dt.timezone.utc).isoformat(), role=role,
                           family=executor['family'], provider='direct',
                           provider_pin=executor.get('sha256', 'UNKNOWN'), **details))

    cancellation = None

    def checked_guard():
        nonlocal cancellation
        cancellation = guard()
        if cancellation:
            emit('cancel', 'CANCELLING')
        return cancellation

    # Timestamp the invocation, but publish only after the owned child has been reaped.
    emit('start', 'RUNNING')
    result = process(argv, str(cwd), environment, prompt, logs['stdout'], logs['stderr'],
                     seconds, checked_guard)
    _validate_completion(result, logs)
    stop = result['stop_reason']
    if cancellation:
        if stop != cancellation:
            raise ValueError('guard cancellation lost')
        state = 'CANCELLED'
    elif stop in ('OUTPUT_LIMIT', 'TIME_LIMIT', 'QUOTA'):
        state = 'BLOCKED'
    elif stop is None:
        state = 'FAILED' if result['exit_code'] else 'WAITING_VERIFICATION'
    else:
        raise ValueError('invalid process stop')
    emit('finish', state, exit_code=result['exit_code'], elapsed_seconds=result['elapsed_seconds'],
         artifacts={name: result[name]['sha256'] for name in logs})
    return result, events
