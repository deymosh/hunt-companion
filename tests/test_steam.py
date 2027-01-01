"""Hunt's playtime from synthetic Steam files (invented account numbers)."""
from hunt_companion import steam


def vdf(minutes: int, last: int) -> str:
    return ('"UserLocalConfigStore"\n{\n"apps"\n{\n"10"\n{\n"Playtime"\t\t"7"\n}\n'
            f'"594650"\n{{\n"LastPlayed"\t\t"{last}"\n"autocloud"\n{{\n"lastexit"\t\t"1"\n}}\n'
            f'"Playtime2wks"\t\t"99"\n"Playtime"\t\t"{minutes}"\n}}\n}}\n}}\n')


def test_parse_playtime_reads_past_a_nested_block():
    assert steam.parse_playtime(vdf(1234, 1700000000)) == (1700000000, 1234)


def test_parse_playtime_skips_a_block_without_one():
    assert steam.parse_playtime('"594650" { "cloud" "1" }\n' + vdf(5, 1)) == (1, 5)
    assert steam.parse_playtime('"594650" { "cloud" "1" }') is None
    assert steam.parse_playtime("") is None


def test_playtime_is_from_the_account_that_played_last(tmp_path):
    for account, minutes, last in (("1", 900, 100), ("2", 50, 200)):
        d = tmp_path / "userdata" / account / "config"
        d.mkdir(parents=True)
        (d / "localconfig.vdf").write_text(vdf(minutes, last), "utf-8")
    assert steam.playtime_minutes(tmp_path) == 50


def test_playtime_without_steam(tmp_path):
    assert steam.playtime_minutes(tmp_path) is None
