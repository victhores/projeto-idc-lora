from lora_bridge.network import Network


def test_duplicate_is_dropped():
    net = Network()
    assert net.on_packet(3, 10, -80, 9.0, now=0.0) == (False, True)
    assert net.on_packet(3, 10, -80, 9.0, now=0.5) == (True, False)
    assert net.on_packet(3, 11, -80, 9.0, now=10.0) == (False, False)


def test_offline_after_three_periods():
    net = Network()
    net.on_packet(3, 1, -80, 9.0, now=0.0)
    assert net.check_offline(now=29.0) == []
    dropped = net.check_offline(now=31.0)
    assert [n.addr for n in dropped] == [3]
    assert net.on_packet(3, 2, -80, 9.0, now=40.0) == (False, True)
