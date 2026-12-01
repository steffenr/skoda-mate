from skoda_mate.budget import RequestBudget


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_ledger_limits_and_command_reserve():
    c = Clock()
    b = RequestBudget(per_hour=20, reserve=4, clock=c)
    for _ in range(16):
        assert b.can_spend()
        b.spend()
    assert not b.can_spend()  # polling stops at 16: four are kept for commands
    assert b.can_spend(command=True)
    for _ in range(4):
        b.spend()
    assert not b.can_spend(command=True)
    c.t += 3601
    assert b.used() == 0 and b.can_spend()


def test_headers_are_authoritative_and_override_the_ledger():
    c = Clock()
    b = RequestBudget(per_hour=20, reserve=4, clock=c)
    b.spend()
    b.observe(limit=20, remaining=5, reset_at=c.t + 1200)  # someone else (the phone app) used the quota
    assert b.remaining() == 1 and b.remaining(command=True) == 5
    b.observe(limit=10, remaining=9, reset_at=c.t + 600)  # the API can change its limit ("not final")
    assert b.per_hour == 10
    c.t += 601  # the window the header described is over: fall back to the ledger
    assert b.remaining(command=True) == 10 - b.used()


def test_header_with_more_room_than_the_ledger_wins():
    """Live case: 15 of Mate's calls in the last hour, but Škoda's window had counted only 11 (9 left).
    The ledger is a sliding hour; Škoda's quota resets on its own schedule, so its word counts both ways."""
    c = Clock()
    b = RequestBudget(per_hour=20, reserve=4, clock=c)
    for _ in range(15):
        c.t += 240
        b.spend()
    b.observe(limit=20, remaining=9, reset_at=c.t + 1500)
    assert b.remaining(command=True) == 9 and b.remaining() == 5
    st = b.status()
    assert st["used"] == 15 and st["quota_used"] == 11  # Mate's own calls vs what Škoda counts
    c.t += 30
    b.spend()  # a call whose response has not arrived yet: the header does not know it
    assert b.remaining(command=True) == 8 and b.status()["quota_used"] == 12
    c.t += 1500  # Škoda's window is over: back to the cautious ledger until the next response
    assert b.remaining(command=True) == 20 - b.used()


def test_wait_follows_the_header_window_while_it_is_trusted():
    """An old call ageing out of the hour frees nothing while Škoda's header counts: wait for its window."""
    c = Clock()
    b = RequestBudget(per_hour=20, reserve=4, clock=c)
    for _ in range(15):
        c.t += 240
        b.spend()
    b.observe(limit=20, remaining=9, reset_at=c.t + 1500)
    c.t += 10
    for _ in range(5):
        b.spend()  # after the header: no slot left for reading
    assert not b.can_spend()
    assert 1480 < b.wait_s() <= 1490  # not the 230 s until the oldest ledger stamp is an hour old
    assert b.status()["next_free_s"] == round(b.wait_s())


def test_header_without_reset_expires_after_an_hour():
    c = Clock()
    b = RequestBudget(per_hour=20, reserve=4, clock=c)
    b.spend()
    b.observe(limit=20, remaining=2, reset_at=None)
    assert b.remaining(command=True) == 2
    c.t += 3601  # never trust a quota snapshot older than the window it describes
    assert b.remaining(command=True) == 20 and b.status()["quota_used"] == 0


def test_429_blocks_everything_until_retry_after():
    c = Clock()
    b = RequestBudget(clock=c)
    b.rate_limited(120)
    assert not b.can_spend() and not b.can_spend(command=True) and 100 < b.wait_s() <= 120
    assert b.status()["limited"]
    c.t += 121
    assert b.can_spend() and b.wait_s() == 0
    b.rate_limited(None)  # no Retry-After: wait a cautious five minutes
    assert 290 < b.wait_s() <= 300


def test_wait_time_and_persistence():
    c = Clock()
    b = RequestBudget(per_hour=5, reserve=1, clock=c)
    for _ in range(4):
        c.t += 60
        b.spend()
    assert not b.can_spend()
    assert 3300 < b.wait_s() <= 3600  # until the oldest call is an hour old
    b2 = RequestBudget(per_hour=5, reserve=1, clock=c)
    b2.load(list(b._stamps))  # a restart forgets nothing
    assert b2.used() == 4 and not b2.can_spend()
    b.configure(per_hour=500)
    assert b.per_hour == 60
