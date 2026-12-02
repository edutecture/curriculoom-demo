import json

import pytest

from app import extensions
from app.store.archive import Dump, UnsupportedVocabulary, VOCABULARY


def _dump(tmp_path, model):
    d = tmp_path / "20260101T000000Z__programme-1__x"
    d.mkdir()
    (d / "model.json").write_text(json.dumps(model))
    return Dump(d)


def test_tagged_model_loads_without_any_adapter(tmp_path, monkeypatch):
    monkeypatch.setattr(extensions, "vocabulary_adapter", lambda: None)
    assert _dump(tmp_path, {"vocabulary": VOCABULARY, "courses": {}}).model()["courses"] == {}


def test_untagged_model_is_refused_without_adapter(tmp_path, monkeypatch):
    monkeypatch.setattr(extensions, "vocabulary_adapter", lambda: None)
    with pytest.raises(UnsupportedVocabulary):
        _dump(tmp_path, {"courses": {}}).model()
