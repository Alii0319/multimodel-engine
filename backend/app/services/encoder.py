"""Lifecycle-managed local CLIP model and projected feature extraction."""

from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
from typing import Any, cast

import numpy as np
from PIL import Image

from app.errors import ArtifactError, InvalidQuery


class ClipEncoder:
    """Load the supplied checkpoint locally and encode CLIP text/image inputs."""

    def __init__(
        self, model: Any, processor: Any, device: Any, projection_dim: int, max_text_tokens: int
    ) -> None:
        self.model = model
        self.processor = processor
        self.device = device
        self.projection_dim = projection_dim
        self.max_text_tokens = max_text_tokens
        self.device_name = str(device)

    @classmethod
    def load(cls, model_dir: Path, requested_device: str) -> ClipEncoder:
        try:
            import torch
            from transformers import AutoProcessor, CLIPModel
        except ImportError as exc:
            raise ArtifactError(
                "Install backend runtime dependencies, including CPU PyTorch "
                "and Transformers, before startup."
            ) from exc

        model_dir = model_dir.expanduser()
        required = (
            "config.json",
            "model.safetensors",
            "processor_config.json",
            "tokenizer.json",
            "tokenizer_config.json",
        )
        missing = [str(model_dir / name) for name in required if not (model_dir / name).is_file()]
        if missing:
            raise ArtifactError(
                f"Checkpoint is missing required local inference files: {', '.join(missing)}"
            )

        device = _resolve_device(torch, requested_device)
        try:
            model: Any = CLIPModel.from_pretrained(str(model_dir), local_files_only=True)
            processor = AutoProcessor.from_pretrained(str(model_dir), local_files_only=True)
        except (OSError, ValueError, RuntimeError) as exc:
            raise ArtifactError(
                f"Could not load the local CLIP checkpoint at {model_dir}; "
                f"verify Transformers compatibility: {exc}"
            ) from exc

        projection_dim = getattr(model, "projection_dim", None)
        if not isinstance(projection_dim, int):
            projection = getattr(model, "visual_projection", None)
            projection_dim = getattr(projection, "out_features", None)
        if not isinstance(projection_dim, int) or projection_dim < 1:
            raise ArtifactError(
                "Loaded CLIP model does not expose a valid projected embedding dimension."
            )
        text_config = getattr(model.config, "text_config", None)
        position_limit = getattr(text_config, "max_position_embeddings", None)
        tokenizer_limit = getattr(getattr(processor, "tokenizer", None), "model_max_length", None)
        if not isinstance(position_limit, int) or position_limit < 2:
            raise ArtifactError(
                "Loaded CLIP text configuration has no valid max_position_embeddings."
            )
        if not isinstance(tokenizer_limit, int) or tokenizer_limit < 2:
            raise ArtifactError("Saved processor tokenizer has no valid model_max_length.")
        max_text_tokens = min(position_limit, tokenizer_limit)

        model.to(device=device, dtype=torch.float32)
        model.eval()
        return cls(model, processor, device, projection_dim, max_text_tokens)

    def encode_text(
        self, query: str, max_query_chars: int = 300, cuda_autocast: bool = True
    ) -> np.ndarray:
        query = query.strip()
        if not query:
            raise InvalidQuery("query must not be blank.")
        if len(query) > max_query_chars:
            raise InvalidQuery(f"query must be at most {max_query_chars} characters.")
        tokenizer = self.processor.tokenizer
        tokenized = tokenizer(query, add_special_tokens=True, truncation=False)
        token_ids = tokenized["input_ids"]
        if len(token_ids) > self.max_text_tokens:
            raise InvalidQuery(
                f"query encodes to {len(token_ids)} tokens; the saved CLIP "
                f"tokenizer limit is {self.max_text_tokens}."
            )
        encoded = self.processor(
            text=[query],
            return_tensors="pt",
            padding=False,
            truncation=False,
        )
        inputs = {key: value.to(self.device) for key, value in encoded.items()}
        with self._inference_context(cuda_autocast):
            output = self.model.get_text_features(**inputs, return_dict=True)
        return self._normalized_projection(output)

    def encode_image(self, image: Image.Image, cuda_autocast: bool = True) -> np.ndarray:
        encoded = self.processor(images=[image], return_tensors="pt")
        inputs = {key: value.to(self.device) for key, value in encoded.items()}
        with self._inference_context(cuda_autocast):
            output = self.model.get_image_features(**inputs, return_dict=True)
        return self._normalized_projection(output)

    def _inference_context(self, cuda_autocast: bool) -> Any:
        import torch

        context = ExitStack()
        context.enter_context(torch.inference_mode())
        if getattr(self.device, "type", None) == "cuda" and cuda_autocast:
            context.enter_context(torch.autocast(device_type="cuda", dtype=torch.float16))
        return context

    def _normalized_projection(self, output: Any) -> np.ndarray:
        import torch

        # Transformers v5 returns BaseModelOutputWithPooling; v4 returned a tensor.
        # `pooler_output` is the projected feature; last_hidden_state is unprojected
        # token/patch data and must never be normalized as the query vector.
        projected: Any
        if isinstance(output, torch.Tensor):
            projected = output
        elif isinstance(output, dict):
            projected = output.get("pooler_output")
        else:
            projected = getattr(output, "pooler_output", None)
        if projected is None and isinstance(output, (tuple, list)):
            candidates = [
                value for value in output if isinstance(value, torch.Tensor) and value.ndim == 2
            ]
            projected = next(
                (value for value in candidates if value.shape[-1] == self.projection_dim),
                None,
            )
        if not isinstance(projected, torch.Tensor):
            raise ArtifactError("CLIP feature method returned no projected tensor (pooler_output).")
        if projected.ndim == 1:
            projected = projected.unsqueeze(0)
        if projected.ndim != 2 or projected.shape[0] != 1:
            raise ArtifactError("CLIP projected feature must have shape (1, embedding_dim).")
        if projected.shape[1] != self.projection_dim:
            raise ArtifactError(
                f"CLIP projected dimension {projected.shape[1]} does not match "
                f"catalogue dimension {self.projection_dim}."
            )
        vector = projected.float()
        norm = torch.linalg.vector_norm(vector, dim=-1, keepdim=True)
        if (
            not torch.isfinite(vector).all()
            or not torch.isfinite(norm).all()
            or torch.any(norm <= 0)
        ):
            raise ArtifactError("CLIP model returned non-finite or zero-norm projected features.")
        normalized = vector / norm
        return cast(
            np.ndarray,
            normalized[0].detach().cpu().numpy().astype(np.float32, copy=False),
        )

    def close(self) -> None:
        model = self.model
        self.model = None
        self.processor = None
        if getattr(self.device, "type", None) == "cuda":
            try:
                import torch

                del model
                torch.cuda.empty_cache()
            except (ImportError, RuntimeError):
                pass


def _resolve_device(torch: Any, requested: str) -> Any:
    if requested == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if requested == "cpu":
        return torch.device("cpu")
    if not torch.cuda.is_available():
        raise ArtifactError(
            f"Device {requested!r} was requested, but CUDA is unavailable "
            "on this host. Select MULTIMODEL_DEVICE=cpu or auto."
        )
    if requested == "cuda":
        return torch.device("cuda")
    index = int(requested.split(":", 1)[1])
    if index >= torch.cuda.device_count():
        raise ArtifactError(
            f"Device {requested!r} was requested, but only "
            f"{torch.cuda.device_count()} CUDA device(s) are available."
        )
    return torch.device(requested)
