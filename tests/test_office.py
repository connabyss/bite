"""Offline checks for .github/office.py, the pixel office at the top of the robot room's board."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("office", ROOT / ".github" / "office.py")
office = importlib.util.module_from_spec(spec)
spec.loader.exec_module(office)

# Every robot CH had on 12-12 (workflow files in bite, trawl, past-forever, connabyss and the site, plus Night
# Clerk's jobs on his PC). A new robot goes here and into office.JOBS together.
ROBOTS_1212 = """
bite.yml bot.yml codeql.yml copy-desk.yml dependabot-auto-merge.yml docs-keeper.yml doorbell.yml findability.yml
front-desk.yml fuzz.yml links.yml publish.yml readme-smoke.yml release-drafter.yml room-issue.yml scorecard.yml
self-check.yml ship-gate.yml stranger-sweep.yml tech-debt-scout.yml tests.yml welcome-keeper.yml welcome.yml
flaky-hunter.yml fresh-catch.yml pages.yml playground.yml release.yml speed.yml test.yml
census.yml demos.yml rosetta.yml siege.yml sign.yml
art.yml desk.yml fan-radar.yml heartbeat.yml insights.yml lessons.yml refresh.yml room.yml wall.yml watchdog.yml
company.yml repairs.yml room-phone.yml sitemap.yml
clerk:label clerk:siege clerk:shelf clerk:teammate clerk:trawl_teammate clerk:hunt clerk:scout clerk:explain_back
clerk:night_shift clerk:night_sort clerk:wake
""".split()


def test_every_robot_sits_at_exactly_one_desk():
    homeless = [job for job in ROBOTS_1212 if job not in office.DESK_OF]
    assert not homeless, f"robots with no desk: {homeless}"
    listed = [job for jobs in office.JOBS.values() for job in jobs.split()]
    assert len(listed) == len(set(listed)), "a robot is at two desks"
    assert set(office.JOBS) == set(office.DESKS)


def test_our_own_workflows_all_have_a_desk():
    for f in (ROOT / ".github" / "workflows").glob("*.yml"):
        assert f.name in office.DESK_OF, f"{f.name} has no desk in office.JOBS"


def test_one_broken_robot_turns_its_desk_red_and_is_named_with_its_run():
    rows = [("connabyss/trawl", "speed.yml", "busy", "u1"), ("connabyss/connabyss", "wall.yml", "broke", "run/9"),
            ("connabyss/bite", "tests.yml", "busy", "u3"), ("connabyss/bite", "front-desk.yml", "late", "run/4")]
    crews, trouble = office.sort_robots(rows)
    assert dict(crews)["PAGES"] == "broke" and dict(crews)["CHECKS"] == "busy"
    assert dict(crews)["RELEASES"] == "asleep" and "MANAGER" not in dict(crews)
    assert trouble[0] == ("PAGES", "connabyss/connabyss", "wall.yml", "broke", "run/9")
    assert ("MANAGER", "connabyss/bite", "front-desk.yml", "late", "run/4") in trouble


def test_a_robot_with_no_desk_is_still_watched():
    crews, trouble = office.sort_robots([("connabyss/bite", "brand-new.yml", "busy", "u")])
    assert trouble == [("MANAGER", "connabyss/bite", "brand-new.yml (not on a desk yet)", "busy", "u")]


def test_the_doorway_shows_three_oldest_and_a_sign_for_the_rest():
    def picture(guests):
        return office.draw(office.sort_robots([])[0], guests).px
    empty, three = picture([]), picture([(1, 30), (2, 2), (3, 5)])
    eight = picture([(1, 30), (2, 2), (3, 5), (4, 500), (5, 1), (6, 26), (7, 3), (8, 0.5)])
    sign = [(x, y) for y in range(4, 11) for x in range(80, 99)]
    assert all(three[y][x] == empty[y][x] for x, y in sign)  # no "+N" with three or fewer
    assert any(eight[y][x] == office.AMBER for x, y in sign)  # "+5" with eight
    tags = [(x, y) for y in range(20, 27) for x in range(100, 148)]
    assert sum(three[y][x] == office.AMBER for x, y in tags) > 0  # 30 hours waited: amber tag
    assert sum(picture([(2, 2), (3, 5)])[y][x] == office.AMBER for x, y in tags) == 0  # under a day: none


def test_your_desk_label_fits_under_your_desk():
    for needs in (0, 1, 12):
        label = f"YOU: {needs}" if needs else "ALL CLEAR"
        assert office.text_width(label) <= 42, label  # wider runs into the manager's name
