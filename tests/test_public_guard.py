import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "check_public", Path(__file__).parents[1] / "scripts" / "check_public.py"
)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

RETRO = {
    "firms": [
        {
            "uid": "CHE-000.222.333",
            "form": "GmbH",
            "bankrupt": "2025-05-01",
            "deleted": "2025-11-01",
        }
    ]
}


def test_clean_data_passes():
    data = {
        "firmsDemo": [{"name": "Beispiel Bau Alpen AG", "uid": "CHE-000.000.001"}],
        "retro": RETRO,
        "cantons": [{"code": "ZH", "firms": 1000}],
    }
    assert guard.check_web(data) == []


def test_real_uid_outside_retro_fails():
    # Prüfziffer ungültig: diese UID wird nie vergeben, sieht aber wie eine echte aus
    data = {"firmsDemo": [{"name": "Beispiel Bau Alpen AG", "uid": "CHE-100.000.160"}]}
    assert guard.check_web(data)


def test_realistic_demo_name_fails():
    data = {"firmsDemo": [{"name": "Ticino Bau AG", "uid": "CHE-000.000.002"}]}
    assert guard.check_web(data)


def test_retro_needs_deletion_after_bankruptcy():
    firm = {**RETRO["firms"][0], "deleted": "2025-04-01"}
    assert guard.check_retro({"firms": [firm]})[0]


def test_small_group_fails():
    assert guard.check_web({"cantons": [{"code": "UR", "firms": 12}]})
