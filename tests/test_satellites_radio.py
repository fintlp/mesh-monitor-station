"""Both add-ons together: the plan that the page Satellites makes for a pass, carried out by the program of the page Radio with a pretend radio."""
import math

from test_radio import B, Pass, Table
from test_radio import program as radio_program  # noqa: F401
from test_radio import talk  # noqa: F401
from test_satellites import HEAD, PLACE, START, STATION, needs_node, with_radio

from conftest import load


@needs_node
def test_a_receiver_follows_a_calculated_pass_from_the_tap_to_the_way_back(radio_program, talk):  # noqa: F811
    satellites = load("addons/satellites/satellites.py", "addon_satellites")
    one = max(satellites.table(satellites.orbits(HEAD + STATION), PLACE, START), key=lambda p: p["highest"])
    table = Table(radio_program, talk)
    flight, tapped = Pass(table), one["rise"] - 60
    [[address, wish]] = with_radio(tapped, table.view, "find(root, 'Tune radio').on.click(); find(root, 'B').on.click(); return sent;", satellites.json.dumps(one))
    assert address == "/addon" and wish["receiver"] == B
    start = table.now
    table.radio.wish(wish, start, tapped + 1)  # the file arrives a moment later
    assert table.view["follows"] == {"receiver": B, "name": "ISS", "until": wish["steps"][-1][0]}
    told, worst = [], 0
    while (wall := tapped + 1 + table.now - start) < one["set"] - 1:
        told += flight.run(1)
        if wall > tapped + 10 and one["rise"] <= wall:
            place = (wall - one["rise"]) / (one["set"] - one["rise"]) * satellites.SHIFTS
            exact = one["down"][0] * 1e6 + one["down"][0] * one["shift"][min(satellites.SHIFTS, math.floor(place))]
            worst = max(worst, abs(table.view["receivers"][B]["frequency"] - exact))
    assert [hertz for _, hertz in told] == [437_810_000, 437_805_000, 437_800_000, 437_795_000, 437_790_000]
    assert worst < 5000, "never further away than one step"
    assert flight.run(15) == [(B, 11)] and table.view["follows"] is None
