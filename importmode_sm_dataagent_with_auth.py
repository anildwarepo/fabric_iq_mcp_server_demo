import typing as t
import time
import uuid
import os
import json
import base64

import msal

# OpenAI SDK internals
from openai import OpenAI
from openai._models import FinalRequestOptions
from openai._types import Omit
from openai._utils import is_given


workspace_id = "b1a1dad3-61f0-4438-be14-1651717fcaf7"
dataagent_id = "ea0d6159-6ec3-46d0-a640-8202356b07bf"

# -----------------------------
# Always prompt: Device Code
# -----------------------------
def acquire_fabric_user_token_device_code() -> str:
    tenant_id = os.getenv("AZURE_TENANT_ID", "organizations")

    # Prefer your own Entra public client app id; fallback to Azure CLI public client id
    client_id = os.getenv("AZURE_CLIENT_ID", "04b07795-8ddb-461a-bbee-02f9e1bf7b46")

    authority = f"https://login.microsoftonline.com/{tenant_id}"

    # Fabric resource scopes (delegated)
    scopes = ["https://api.fabric.microsoft.com/.default"]

    app = msal.PublicClientApplication(client_id=client_id, authority=authority)

    flow = app.initiate_device_flow(scopes=scopes)
    if "message" not in flow:
        raise RuntimeError(f"Device code flow init failed: {flow}")

    print(flow["message"])

    result = app.acquire_token_by_device_flow(flow)
    if "access_token" not in result:
        raise RuntimeError(f"Device code auth failed: {json.dumps(result, indent=2)}")

    token = result["access_token"]
    _print_token_debug(token)
    return token


def _print_token_debug(access_token: str) -> None:
    try:
        payload_b64 = access_token.split(".")[1]
        payload_b64 += "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64).decode("utf-8"))
        print("\n--- Token debug ---")
        print("aud:", payload.get("aud"))
        print("tid:", payload.get("tid"))
        print("upn/preferred_username:", payload.get("upn") or payload.get("preferred_username"))
        print("scp:", payload.get("scp"))
        print("-------------------\n")
    except Exception as e:
        print(f"[warn] Could not decode token payload for debug: {e}")


# -----------------------------
# Fabric OpenAI client wrapper
# -----------------------------
base_url = f"https://api.fabric.microsoft.com/v1/workspaces/{workspace_id}/dataagents/{dataagent_id}/aiassistant/openai"


class FabricOpenAI(OpenAI):
    def __init__(
        self,
        *,
        auth_token: str,
        api_version: str = "2024-05-01-preview",
        **kwargs: t.Any,
    ) -> None:
        self._auth_token = auth_token
        self.api_version = api_version

        default_query = kwargs.pop("default_query", {})
        default_query["api-version"] = self.api_version

        super().__init__(
            api_key="",  # auth handled via Bearer token
            base_url=base_url,
            default_query=default_query,
            **kwargs,
        )

    def _prepare_options(self, options: FinalRequestOptions) -> None:
        headers: dict[str, str | Omit] = {**options.headers} if is_given(options.headers) else {}
        options.headers = headers

        headers["Authorization"] = f"Bearer {self._auth_token}"
        headers.setdefault("Accept", "application/json")
        headers.setdefault("ActivityId", str(uuid.uuid4()))

        return super()._prepare_options(options)


# -----------------------------
# Message helpers
# -----------------------------
def extract_text_from_message(msg) -> str:
    parts: list[str] = []
    content = getattr(msg, "content", None) or []
    for block in content:
        btype = getattr(block, "type", None)
        if btype == "text":
            text_obj = getattr(block, "text", None)
            value = getattr(text_obj, "value", None)
            parts.append(value if isinstance(value, str) else str(text_obj))
        else:
            if btype:
                parts.append(f"[{btype}]")
    return "\n".join(p for p in parts if p).strip()


def print_new_assistant_messages(client: FabricOpenAI, thread_id: str, last_seen_count: int) -> int:
    page = client.beta.threads.messages.list(thread_id=thread_id, order="asc")
    messages = list(page)

    for msg in messages[last_seen_count:]:
        if getattr(msg, "role", None) == "assistant":
            text = extract_text_from_message(msg)
            print(f"\nassistant: {text if text else '[no text content]'}\n")

    return len(messages)


def poll_run_until_done(
    client: FabricOpenAI,
    thread_id: str,
    run_id: str,
    *,
    timeout_seconds: int = 300,
    poll_interval: float = 2.0,
):
    terminal_states = {"completed", "failed", "cancelled", "requires_action"}
    start = time.time()

    run = client.beta.threads.runs.retrieve(thread_id=thread_id, run_id=run_id)
    while run.status not in terminal_states:
        if time.time() - start > timeout_seconds:
            raise TimeoutError(f"Run polling exceeded {timeout_seconds} seconds (last status={run.status})")
        print(f"Status: {run.status}")
        time.sleep(poll_interval)
        run = client.beta.threads.runs.retrieve(thread_id=thread_id, run_id=run_id)

    return run


# -----------------------------
# Chat loop
# -----------------------------
def main() -> None:
    auth_token = acquire_fabric_user_token_device_code()
    client = FabricOpenAI(auth_token=auth_token)

    assistant = client.beta.assistants.create(model="not used")
    thread = client.beta.threads.create()

    print("Fabric chat loop started. Type 'exit' or 'quit' to end.\n")

    last_seen_count = 0
    try:
        while True:
            user_text = input("you: ").strip()
            if not user_text:
                continue
            if user_text.lower() in {"exit", "quit"}:
                break

            client.beta.threads.messages.create(
                thread_id=thread.id,
                role="user",
                content=user_text,
            )

            run = client.beta.threads.runs.create(
                thread_id=thread.id,
                assistant_id=assistant.id,
            )

            run = poll_run_until_done(client, thread.id, run.id)

            if run.status != "completed":
                print(f"\n[run finished with status: {run.status}]\n")

            last_seen_count = print_new_assistant_messages(client, thread.id, last_seen_count)

    finally:
        try:
            client.beta.threads.delete(thread_id=thread.id)
        except Exception as e:
            print(f"[warn] Failed to delete thread: {e}")

    print("Goodbye!")


if __name__ == "__main__":
    main()
