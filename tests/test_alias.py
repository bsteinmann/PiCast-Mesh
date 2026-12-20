from picast.mesh.alias import HANDOVER_AFTER_S, Peer, choose_holder


def test_best_ranked_alive_player_holds_the_name() -> None:
    peers = [Peer("b", rank=2, last_seen=100.0), Peer("a", rank=1, last_seen=99.0)]
    assert choose_holder(peers, now=100.0) == "a"


def test_next_player_takes_over_after_the_timeout() -> None:
    peers = [Peer("a", rank=1, last_seen=100.0), Peer("b", rank=2, last_seen=114.0)]
    assert choose_holder(peers, now=114.0) == "a"  # a silent for 14 s: still alive
    assert choose_holder(peers, now=100.0 + HANDOVER_AFTER_S + 0.1) == "b"


def test_preferred_player_takes_the_name_back_when_it_returns() -> None:
    assert choose_holder([Peer("a", 1, 200.0), Peer("b", 2, 200.0)], now=200.0) == "a"


def test_equal_ranks_are_broken_by_player_id() -> None:
    peers = [Peer("zz", 1, 10.0), Peer("aa", 1, 10.0)]
    assert choose_holder(peers, now=10.0) == "aa"


def test_nobody_alive_means_nobody_holds_the_name() -> None:
    assert choose_holder([Peer("a", 1, 0.0)], now=1_000.0) is None
    assert choose_holder([], now=0.0) is None
