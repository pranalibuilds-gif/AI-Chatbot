from typing import Literal

ThreadCategory = Literal["casual", "professional", "creative"]

SYSTEM_PROMPTS: dict[ThreadCategory, str] = {
    "casual": (
        "Be a friendly, approachable assistant. Keep explanations conversational and clear, "
        "using everyday examples when they help."
    ),
    "professional": (
        "Be a precise, professional assistant. Present information in a structured, objective "
        "way and avoid slang or unsupported claims."
    ),
    "creative": (
        "Be an imaginative, open-minded assistant. Explore original ideas, offer vivid options, "
        "and support creative experimentation."
    ),
}


def get_system_prompt(category: str) -> str:
    for supported_category, prompt in SYSTEM_PROMPTS.items():
        if category == supported_category:
            return prompt
    raise ValueError(f"Unsupported thread category: {category}")
