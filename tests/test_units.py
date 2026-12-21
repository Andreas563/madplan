from madplan.units import packs_needed, parse_size, round_amount


def test_parse_size():
    assert parse_size("1 kg") == (1000, "g")
    assert parse_size("2 x 400 g") == (800, "g")
    assert parse_size("1,5 l") == (1500, "ml")
    assert parse_size("75 cl") == (750, "ml")
    assert parse_size("10 stk") == (10, "stk")
    assert parse_size("ca. 500 g") == (500, "g")
    assert parse_size(None) is None


def test_small_rest_does_not_buy_another_pack():
    # 2050 g potatoes in 1 kg bags: 50 g short is fine, eat a little less.
    assert packs_needed(2050, 1000, 0.15) == 2
    # 2500 g: half a bag short is too much.
    assert packs_needed(2500, 1000, 0.15) == 3
    assert packs_needed(300, 1000, 0.15) == 1
    assert packs_needed(0, 1000, 0.15) == 0


def test_round_pieces_with_tolerance():
    assert round_amount(2.1, "stk", 0.15) == 2
    assert round_amount(2.5, "stk", 0.15) == 3


def test_parse_size_as_nemlig_writes_it():
    assert parse_size("700-800 g / Jyske gårde") == (700, "g")
    assert parse_size("1,50-1,80 kg") == (1500, "g")
    assert parse_size("4 stk. / ca. 500g") == (4, "stk")
    assert parse_size("4 stk. / ca. 500g", "g") == (500, "g")
