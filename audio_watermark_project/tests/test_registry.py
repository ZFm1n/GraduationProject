from concurrent.futures import ThreadPoolExecutor

from src.database.registry import DuplicateRegistration, Registry


def test_concurrent_registration_and_reopen(tmp_path):
    path = tmp_path / "works.db"

    def register(holder):
        try:
            return Registry(path).register("MUSIC001", "示例", holder, "source.wav", "v1")
        except DuplicateRegistration:
            return None

    with ThreadPoolExecutor(2) as workers:
        results = list(workers.map(register, ["A", "B"]))
    winners = [r for r in results if r is not None]
    assert len(winners) == 1
    db = Registry(path)
    assert db.lookup("MUSIC001") == winners[0]
    assert db.lookup("MUSIC999") is None
    assert db.list_works() == winners


def test_selective_audio_export_writes_only_requested_file(tmp_path):
    from config import PROJECT_ROOT
    from src.database.detection import inspect_media
    from src.video.registered_export import register_export

    db = Registry(tmp_path / "works.db")
    work = tmp_path / "work"
    work.mkdir()
    destination = tmp_path / "outputs"
    destination.mkdir()
    source = PROJECT_ROOT / "tests" / "assets" / "wavmark_example.wav"
    _, outputs = register_export(source, source.name, work, db, "MUSIC098", "格式测试", "测试",
                                 "", output_dir=destination, formats=["m4a"])
    assert outputs == {"m4a": destination / "marked.m4a"}
    assert list(destination.iterdir()) == [outputs["m4a"]]
    assert inspect_media(outputs["m4a"], db)["copyright_id"] == "MUSIC098"
