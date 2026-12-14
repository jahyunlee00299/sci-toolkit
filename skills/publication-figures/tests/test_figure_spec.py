"""figure_spec.py: a spec missing a field, a ghost reference image, or a bad intent must not pass."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import figure_spec as fs  # noqa: E402

OK = ["intent=do", "orientation=landscape", "panels=a:yield, b:titer", "align=letters top-left", "place=legend in b"]


def test_complete_spec_passes(capsys):
    assert fs.main(OK) == 0
    assert capsys.readouterr().out.startswith("SPEC: intent=do")


def test_each_missing_field_fails(capsys):
    for i in range(len(OK)):
        rc = fs.main(OK[:i] + OK[i + 1:])
        assert rc == 1, OK[i]
    assert "missing or empty" in capsys.readouterr().out


def test_empty_value_fails():
    assert fs.main(["intent=do", "orientation=", "panels=a", "align=x", "place=y"]) == 1


def test_bad_intent_fails(capsys):
    assert fs.main([OK[0].replace("do", "maybe"), *OK[1:]]) == 1
    assert "intent must be" in capsys.readouterr().out


def test_ask_intent_forbids_render(capsys):
    assert fs.main(["intent=ask", *OK[1:]]) == 0
    assert "no render" in capsys.readouterr().out


def test_ref_must_exist_and_be_described(tmp_path, capsys):
    assert fs.main([*OK, f"ref={tmp_path / 'nope.png'}", "ref_seen=x"]) == 1
    img = tmp_path / "s.png"
    img.write_bytes(b"x")
    assert fs.main([*OK, f"ref={img}"]) == 1
    assert "ref_seen empty" in capsys.readouterr().out
    assert fs.main([*OK, f"ref={img}", "ref_seen=two stacked panels"]) == 0


def test_ref_seen_without_ref_fails():
    assert fs.main([*OK, "ref_seen=something"]) == 1


def test_garbage_and_help_are_unusable(capsys):
    assert fs.main(["no equals sign here", "x"]) == 2
    assert fs.main([]) == 2
    assert fs.main(["--help"]) == 2


def test_single_quoted_argument_form():
    assert fs.main(['intent=do orientation=portrait panels="a:x, b:y" align="top-left" place="legend below"']) == 0
