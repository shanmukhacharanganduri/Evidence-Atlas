import pytest

from reviews import ReviewStore

ROW = {"Criterion": "Attendance", "Finding": "75% is mandatory.", "source": "a.pdf", "page": "2"}
EMPTY = {"Criterion": "Library", "Finding": "None found.", "source": "", "page": ""}


@pytest.fixture
def store(tmp_path):
    return ReviewStore(tmp_path / "data" / "reviews.sqlite3")


def test_decision_survives_a_restart_and_is_kept_per_scope(store, tmp_path):
    store.save("KMIT", ROW, "Verified", " checked ", " Asha ")
    (row,) = ReviewStore(tmp_path / "data" / "reviews.sqlite3").apply("KMIT", [ROW])
    assert (row["Review"], row["review_note"], row["reviewer"], row["review_stale"]) == ("Verified", "checked", "Asha", False)
    assert row["reviewed_at"] and store.apply("NGIT", [ROW])[0]["Review"] == "Not reviewed"


def test_changed_evidence_marks_the_review_stale(store):
    store.save("KMIT", ROW, "Verified")
    (row,) = store.apply("KMIT", [{**ROW, "Finding": "65% is mandatory."}])
    assert row["Review"] == "Verified" and row["review_stale"]


def test_a_decision_can_be_replaced_and_withdrawn(store):
    store.save("KMIT", ROW, "Verified")
    store.save("KMIT", ROW, "Rejected", "wrong year")
    assert store.apply("KMIT", [ROW])[0]["Review"] == "Rejected"
    store.save("KMIT", ROW, "Not reviewed")
    assert store.apply("KMIT", [ROW])[0]["reviewed_at"] == ""


def test_missing_evidence_cannot_be_verified(store):
    with pytest.raises(ValueError, match="needs located evidence"):
        store.save("KMIT", EMPTY, "Verified")
    store.save("KMIT", EMPTY, "Needs follow-up")
    with pytest.raises(ValueError, match="Unknown"):
        store.save("KMIT", ROW, "Approved")
