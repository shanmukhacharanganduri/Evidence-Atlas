import numpy as np

from dense_index import build_matrix, top_matches


class Encoder:
    def __init__(self):
        self.calls = []

    def __call__(self, texts):
        self.calls.append(list(texts))
        return np.array([[len(text), 1.0] for text in texts], dtype=np.float32)


def test_only_new_text_is_encoded_and_order_follows_the_input(tmp_path):
    path, encode = tmp_path / "e.npz", Encoder()
    build_matrix(["a", "bbb"], encode, path, "m")
    matrix = build_matrix(["cc", "bbb", "a", "cc"], encode, path, "m")
    assert encode.calls == [["a", "bbb"], ["cc"]]
    assert matrix[:, 0].tolist() == [2, 3, 1, 2]


def test_store_is_reused_across_runs_but_not_across_models(tmp_path):
    path, encode = tmp_path / "e.npz", Encoder()
    build_matrix(["a"], encode, path, "m")
    build_matrix(["a"], encode, path, "m")
    assert len(encode.calls) == 1
    build_matrix(["a"], encode, path, "other")
    assert len(encode.calls) == 2


def test_damaged_store_is_rebuilt(tmp_path):
    path, encode = tmp_path / "e.npz", Encoder()
    path.write_bytes(b"garbage")
    assert build_matrix(["abcd"], encode, path, "m")[0, 0] == 4
    assert not list(tmp_path.glob("*.tmp"))


def test_top_matches_are_sorted_and_respect_the_allowed_subset():
    scores = np.array([0.1, 0.9, 0.5, 0.9])
    assert top_matches(scores, 3) == [1, 3, 2]
    assert top_matches(scores, 5, np.array([0, 2])) == [2, 0]
    assert top_matches(scores, 5, np.array([], dtype=int)) == []
