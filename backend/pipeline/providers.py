"""Chooses the model provider from config.json in the repository root.

`provider` is `grok` or `claude`. Without it, Grok is used. Each provider has
its own two entries: the key (`grok`, `claude`) and the model name
(`grok_model`, `claude_model`). A key is never printed, logged or put into an
error text.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.pipeline.claude import ClaudeSender, make_client
from backend.pipeline.errors import PipelineError
from backend.pipeline.grok import GrokSender
from backend.pipeline.inputs import REPO_ROOT
from backend.pipeline.model import ProviderModel

CONFIG_PATH = REPO_ROOT / "config.json"
PROVIDERS = ("grok", "claude")
DEFAULT_PROVIDER = "grok"


@dataclass(frozen=True)
class Settings:
    provider: str
    key: str
    model_name: str


def read_config(path: Path) -> dict[str, Any]:
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise PipelineError(f"{path.name} does not exist, so no model can be reached.") from None
    except ValueError:
        raise PipelineError(f"{path.name} is not valid JSON.") from None
    if not isinstance(config, dict):
        raise PipelineError(f"{path.name} must hold a JSON object.")
    return config


def read_settings(path: Path = CONFIG_PATH) -> Settings:
    """The chosen provider with its key and its model name."""
    config = read_config(path)
    provider = config.get("provider", DEFAULT_PROVIDER)
    if provider not in PROVIDERS:
        raise PipelineError(f'{path.name}: "provider" must be "grok" or "claude".')
    key, model_name = config.get(provider), config.get(f"{provider}_model")
    if not all(isinstance(value, str) and value.strip() for value in (key, model_name)):
        raise PipelineError(
            f"{path.name} needs the keys {provider} and {provider}_model, because the provider is {provider}."
        )
    return Settings(provider, key.strip(), model_name.strip())


def model_from_config(path: Path = CONFIG_PATH) -> ProviderModel:
    settings = read_settings(path)
    if settings.provider == "claude":
        send = ClaudeSender(make_client(settings.key), settings.model_name)
    else:
        send = GrokSender(settings.key, settings.model_name)
    return ProviderModel(settings.provider, settings.model_name, send)
