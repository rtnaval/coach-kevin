"""
Core agent loop using the Anthropic Claude API with tool use.
"""

import json
import logging
from datetime import date

import anthropic

import config
from agent.prompts import build_system_prompt
from agent.tools import TOOL_SPECS, handle_tool_call

logger = logging.getLogger(__name__)

MODEL = "claude-opus-4-8"
MAX_TOKENS = 4096
MAX_TOOL_ROUNDS = 10  # safety limit to prevent infinite loops

# Prompt cache: mark the last tool spec so the system prompt + all tools are cached
# together as a single cache block. The system prompt changes at most once per day.
_TOOLS_WITH_CACHE = [
    *TOOL_SPECS[:-1],
    {**TOOL_SPECS[-1], "cache_control": {"type": "ephemeral"}},
]


def run_agent(conversation_history: list[dict]) -> tuple[str, list[dict]]:
    """
    Run one turn of the agent loop: send the conversation to Claude,
    handle any tool calls, and return the final text response.

    Args:
        conversation_history: List of message dicts (role + content) representing
                               the full conversation so far.

    Returns:
        Tuple of:
            - str: The agent's final text response for this turn.
            - list[dict]: Updated conversation history including this turn.
    """
    api_key = config.ANTHROPIC_API_KEY
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY is not set in .env")

    client = anthropic.Anthropic(api_key=api_key)
    system_prompt = build_system_prompt(today=str(date.today()))
    messages = list(conversation_history)
    rounds = 0
    logger.info("Starting agent turn (history length: %d)", len(messages))

    while rounds < MAX_TOOL_ROUNDS:
        rounds += 1

        try:
            response = client.messages.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                output_config={"effort": "medium"},
                # Prompt caching: the system block and all tool definitions are cached.
                # On cache hit this cuts both latency and token cost for the static content.
                system=[
                    {
                        "type": "text",
                        "text": system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                tools=_TOOLS_WITH_CACHE,
                messages=messages,
            )
        except anthropic.AuthenticationError:
            raise ValueError(
                "Invalid Anthropic API key — check ANTHROPIC_API_KEY in .env"
            )
        except anthropic.RateLimitError:
            raise ValueError("Anthropic rate limit hit — wait a moment and try again")
        except anthropic.APIConnectionError:
            raise ValueError(
                "Could not connect to Claude API — check your internet connection"
            )

        text_parts = [block.text for block in response.content if block.type == "text"]

        if response.stop_reason == "end_turn":
            final_text = "\n".join(text_parts)
            messages.append({"role": "assistant", "content": response.content})
            logger.info("Agent turn complete after %d round(s)", rounds)
            return final_text, messages

        if response.stop_reason == "tool_use":
            messages.append({"role": "assistant", "content": response.content})

            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    logger.info("Tool call: %s", block.name)
                    try:
                        result = handle_tool_call(block.name, block.input)
                    except Exception as e:
                        logger.exception("Tool %s raised an error", block.name)
                        # Return error to agent so it can respond gracefully
                        result = json.dumps({"error": str(e)})
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result,
                        }
                    )

            messages.append({"role": "user", "content": tool_results})

        else:
            final_text = (
                "\n".join(text_parts)
                or f"Unexpected stop reason: {response.stop_reason}"
            )
            messages.append({"role": "assistant", "content": response.content})
            return final_text, messages

    logger.warning(
        "Agent hit MAX_TOOL_ROUNDS (%d) — returning loop guard message", MAX_TOOL_ROUNDS
    )
    return "Sorry, I got stuck in a loop. Please try again.", messages
