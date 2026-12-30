from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from pydantic import ValidationError

from app.config import PROJECT_ROOT, Settings
from app.errors import ArtifactError
from app.services.encoder import ClipEncoder, _resolve_device


def test_settings_resolve_default_and_relative_paths_from_project_root(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(_env_file=None)

    assert settings.model_dir == PROJECT_ROOT / "model" / "epoch_02"
    assert settings.catalog_dir == PROJECT_ROOT / "model" / "catalog"
    assert settings.image_cache_dir == PROJECT_ROOT / ".cache" / "catalog-images"
    assert Settings(_env_file=None, model_dir="custom/model").model_dir == (
        PROJECT_ROOT / "custom" / "model"
    )


@pytest.mark.parametrize(
    "values",
    [
        {"device": "tpu"},
        {"max_top_k": 21},
        {"max_top_k": 3, "default_top_k": 4},
        {"max_upload_bytes": 0},
        {"inference_queue_limit": -1},
    ],
)
def test_invalid_settings_fail_validation(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_transformers_feature_output_uses_projected_pooler_output() -> None:
    torch = pytest.importorskip("torch")
    encoder = ClipEncoder(
        model=object(),
        processor=None,
        device=torch.device("cpu"),
        projection_dim=2,
        max_text_tokens=77,
    )
    projected = torch.tensor([[3.0, 4.0]])
    structured = SimpleNamespace(
        last_hidden_state=torch.ones((1, 77, 768)),
        pooler_output=projected,
    )

    normalized_structured = encoder._normalized_projection(structured)
    normalized_tensor = encoder._normalized_projection(projected)

    assert normalized_structured.tolist() == pytest.approx([0.6, 0.8])
    assert np.allclose(normalized_structured, normalized_tensor)
    with pytest.raises(ArtifactError, match="no projected tensor"):
        encoder._normalized_projection(SimpleNamespace(last_hidden_state=torch.ones((1, 77, 2))))


def test_transformers_tuple_output_chooses_2d_projected_tensor() -> None:
    torch = pytest.importorskip("torch")
    encoder = ClipEncoder(
        model=object(),
        processor=None,
        device=torch.device("cpu"),
        projection_dim=2,
        max_text_tokens=77,
    )
    projected = torch.tensor([[0.0, 5.0]])
    result = encoder._normalized_projection((torch.ones((1, 77, 2)), projected))
    assert result.tolist() == pytest.approx([0.0, 1.0])


def test_cpu_device_and_unavailable_cuda_behavior() -> None:
    torch = pytest.importorskip("torch")
    assert str(_resolve_device(torch, "cpu")) == "cpu"
    if torch.cuda.is_available():
        assert str(_resolve_device(torch, "cuda")).startswith("cuda")
    else:
        with pytest.raises(ArtifactError, match="CUDA is unavailable"):
            _resolve_device(torch, "cuda")


def test_tokenizer_limit_is_not_silently_truncated() -> None:
    pytest.importorskip("torch")

    class TinyTokenizer:
        def __call__(self, query: str, **_: object) -> dict[str, list[int]]:
            del query
            return {"input_ids": list(range(78))}

    class TinyProcessor:
        tokenizer = TinyTokenizer()

        def __call__(self, **_: object) -> dict[str, object]:
            raise AssertionError("processor should not be called when token limit is exceeded")

    encoder = ClipEncoder(
        model=object(),
        processor=TinyProcessor(),
        device=SimpleNamespace(type="cpu"),
        projection_dim=2,
        max_text_tokens=77,
    )
    with pytest.raises(Exception, match="tokenizer limit is 77"):
        encoder.encode_text("query")
