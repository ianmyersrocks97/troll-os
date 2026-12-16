"""Public CPU fixture only. No enrollment, network, payout or host files.

The host test uses an in-memory HIVE kv fixture. These are cooperative limits,
not VM isolation. There is no interface for submitting code, data or private jobs.
"""
from math import isqrt
import sqlite3
from time import monotonic, process_time
from threading import RLock

JOB = "public-prime-count-4096-v1"
N = 4096
CREDIT = 'a2/community/rehearsal/' + JOB


def sieve(check):
    # Fixed 4097-byte work buffer. No user-provided bounds.
    flags = bytearray([1]) * (N + 1)
    for prime in range(2, isqrt(N) + 1):
        check()
        if flags[prime]:
            for i in range(prime * prime, N + 1, prime):
                if i % 64 == 0:
                    check()
                flags[i] = 0
    return sum(flags) - 2


def recompute(check):
    count = 0
    for n in range(2, N + 1):
        check()
        count += all(n % k for k in range(2, isqrt(n) + 1))
    return count


class IdleNode:
    def __init__(self, store):
        self.db = store.db
        self._guard = RLock()
        self._generation = 0
        self._consent = False

    def opt_in(self):
        with self._guard:
            self._generation += 1
            self._consent = True

    def withdraw(self):
        with self._guard:
            self._consent = False
            self._generation += 1

    def credit(self):
        # Reopen a lost acknowledgement without recomputing or issuing a second point.
        row = self.db.execute("SELECT value FROM kv WHERE key=?", (CREDIT,)).fetchone()
        if row is None:
            return 0
        if row[0] != "1":
            raise ValueError("invalid fixture credit")
        return 1

    def run(self, foreground, job=JOB, *, resources_available=lambda: True):
        with self._guard:
            if not self._consent or job != JOB:
                raise PermissionError("no consent or unsupported job")
            generation = self._generation
        if self.db.isolation_level is not None or self.db.in_transaction:
            raise RuntimeError("autocommit fixture store required")
        wall_end, cpu_end = monotonic() + 2, process_time() + 1

        def check():
            if (foreground() is not False or resources_available() is not True
                    or not self._consent
                    or generation != self._generation):
                raise InterruptedError("foreground, resources or consent changed")
            if monotonic() >= wall_end or process_time() >= cpu_end:
                raise TimeoutError("fixture budget")

        check()
        if self.credit():
            raise PermissionError("already credited")
        result = sieve(check)
        check()
        independent = recompute(check)
        if type(result) is not int or type(independent) is not int or result != independent:
            raise ValueError("independent verifier mismatch")
        check()
        # Reserve the unique key, then sample once more before committing.
        # Withdrawing while the database is busy still invalidates this run.
        try:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                self.db.execute("INSERT INTO kv(key,value) VALUES (?,?)", (CREDIT, "1"))
                check()
                with self._guard:
                    if not self._consent or generation != self._generation:
                        raise InterruptedError("withdrawn before credit")
                    self.db.commit()
        except sqlite3.IntegrityError:
            raise PermissionError("already credited") from None
        return dict(job=JOB, answer=result, verified=independent, fixture_points=1,
                    monetary=False, scope="single-process synthetic rehearsal")
