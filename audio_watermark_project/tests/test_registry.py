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
