"""Serving backend implementations registered with Crucible."""

from crucible.backends.base import Backend, BackendError, LoadedInfo, OperationalCheck
from crucible.backends.llamacpp import LlamaCppBackend
from crucible.backends.lmstudio import LMStudioBackend
from crucible.backends.ollama import OllamaBackend
from crucible.backends.openai_compat import OpenAICompatBackend
from crucible.backends.vllm import VLLMBackend

__all__ = [
    "Backend",
    "BackendError",
    "LoadedInfo",
    "OperationalCheck",
    "LlamaCppBackend",
    "LMStudioBackend",
    "OllamaBackend",
    "OpenAICompatBackend",
    "VLLMBackend",
]
