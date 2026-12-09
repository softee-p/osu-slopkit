import re
import xml.etree.ElementTree as ET

import pytest

from osutk import share
from osutk.store import connect
from test_phase2_cli_server import season  # noqa: F401  (fixture)

PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture()
def sc(season):  # noqa: F811
    tmp, db = season
    c = connect(db)
    yield c, tmp
    c.close()


@pytest.mark.parametrize("kind", ["session", "pb", "radar", "replay"])
def test_cards_svg_and_png(sc, kind):
    c, tmp = sc
    card = share.make_card(c, kind)
    svg = card.svg()
    root = ET.fromstring(svg)
    assert root.get("width") == "1200" and root.get("height") == "630"
    assert "http" not in svg.replace("http://www.w3.org/2000/svg", "") and "<script" not in svg
    png = card.png()
    assert png[:8] == PNG
    from PIL import Image
    import io
    assert Image.open(io.BytesIO(png)).size == (1200, 630)
    assert share.write_card(card, tmp / f"{kind}.png").read_bytes()[:8] == PNG
    assert share.write_card(card, tmp / f"{kind}.svg").read_text().startswith("<svg")


def test_card_rendering_is_deterministic(sc):
    c, _ = sc
    assert share.make_card(c, "radar").svg() == share.make_card(c, "radar").svg()
    assert share.make_card(c, "radar").png() == share.make_card(c, "radar").png()


def test_card_errors(sc, conn):
    c, _ = sc
    with pytest.raises(ValueError):
        share.make_card(c, "nope")
    with pytest.raises(LookupError):
        share.make_card(conn, "session")  # empty database


def test_site_is_self_contained(sc):
    c, tmp = sc
    out = tmp / "site"
    r = share.export_site(c, out)
    names = sorted(p.name for p in out.glob("*.html"))
    assert names == ["cards.html", "index.html", "plays.html", "replays.html", "sessions.html"]
    for p in out.glob("*.html"):
        html = p.read_text()
        assert "<script" not in html and not re.search(r"(src|href)=\"(https?:)?//", html), p.name
        assert "Content-Security-Policy" in html and "default-src 'none'" in html
        for link in re.findall(r'(?:src|href)="([^"#]+)"', html):
            assert (out / link).is_file(), f"{p.name} links to missing {link}"
    assert (out / "cards" / "radar.svg").is_file() and (out / "cards" / "radar.png").read_bytes()[:8] == PNG
    assert r["png"] and len(r["pages"]) == 5
    with pytest.raises(FileExistsError):
        share.export_site(c, out)
    share.export_site(c, out, force=True, cards_png=False)


def test_png_without_pillow_is_a_clear_error(sc, monkeypatch, capsys):
    import builtins
    real = builtins.__import__

    def no_pil(name, *a, **k):
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError("no PIL")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_pil)
    c, tmp = sc
    with pytest.raises(share.PillowMissing):
        share.make_card(c, "radar").png()
    assert not share.has_png()
    assert share.make_card(c, "radar").svg().startswith("<svg")
