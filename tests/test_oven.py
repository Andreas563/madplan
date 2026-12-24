from madplan import oven
from madplan.recipes import find


def test_only_what_the_steps_say_about_the_oven():
    assert oven.split(45, ["Kog ris i 12 min.", "Bag ved 200 °C i 25-30 min."]) == (15, 30)
    assert oven.split(300, ["Steg under låg ved 140 °C i ca. 4½ time."]) == (30, 270)
    assert oven.split(30, ["Steg kødet, til det er 65 °C i midten, i 10 min."]) == (30, 0)
    assert oven.split(30, ["Kom det i ovnen."]) == (30, 0)
    assert oven.split(30, ["Bag dem på en pande i 2 min på hver side."]) == (30, 0)


def test_work_and_oven_never_exceed_the_whole():
    assert oven.split(40, ["Bag i 60 min."]) == (10, 30)


def test_a_built_in_dish_tells_them_apart():
    lasagne = find("it-lasagne")
    assert lasagne.oven_minutes and lasagne.minutes + lasagne.oven_minutes == 75
