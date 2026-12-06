"""tools/scan_collection.py: merging of page readings, saving, and the dry run that clicks nothing."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import scan_collection as sc  # noqa: E402


def r(name, level, have=None, need=None):
    return {"name": name, "level": level, "have": have, "need": need, "unlocked": True, "row": 0, "col": 0}


def test_a_level_beats_no_level_and_unnamed_tiles_are_counted_not_guessed():
    found, unknown = {}, []
    sc.merge(found, unknown, [r("Knight", None), r(None, 5), r("Wizard", 7, 9, 50)], 0)
    sc.merge(found, unknown, [r("Knight", 7, 9, 200), r("Wizard", None)], 1)
    assert found["Knight"]["level"] == 7 and found["Wizard"]["level"] == 7 and len(unknown) == 1


def test_save_merges_into_the_account_file_and_keeps_levels_it_did_not_read(tmp_path):
    p = tmp_path / "acc.json"
    p.write_text(json.dumps({"levels": {"Knight": 4, "Arrows": 1}, "enemy_level_default": 4}), encoding="utf-8")
    sc.save({"Knight": r("Knight", 7), "Arrows": r("Arrows", None), "Wizard": r("Wizard", 7)}, p)
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert doc["levels"] == {"Knight": 7, "Arrows": 1, "Wizard": 7} and doc["enemy_level_default"] == 4


def test_the_default_is_a_dry_run(capsys):
    assert sc.main([]) == 0 and "dry run" in capsys.readouterr().out
