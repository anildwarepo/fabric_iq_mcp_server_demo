import typing as t
import time
import uuid
import os
import subprocess
import json

# OpenAI SDK internals
from openai import OpenAI
from openai._models import FinalRequestOptions
from openai._types import Omit
from openai._utils import is_given

# Function to get Azure CLI token
def get_azure_token():
    try:
        result = subprocess.run([
            'az', 'account', 'get-access-token', 
            '--resource', 'https://api.fabric.microsoft.com/'
        ], capture_output=True, text=True, check=True)
        token_data = json.loads(result.stdout)
        return token_data['accessToken']
    except (subprocess.CalledProcessError, FileNotFoundError, KeyError):
        return None

# Try to import SynapseML, use fallback if not available
try:
    from synapse.ml.mlflow import get_mlflow_env_config
    configs = get_mlflow_env_config()
    auth_token = configs.driver_aad_token
except ImportError:
    # Fallback: try to get token from environment variables or Azure CLI
    auth_token = (
        os.environ.get("FABRIC_TOKEN") or 
        os.environ.get("AZURE_TOKEN") or 
        get_azure_token() or 
        ""
    )
    if not auth_token:
        print("Error: No authentication token available. Please:")
        print("1. Set FABRIC_TOKEN environment variable, or")
        print("2. Set AZURE_TOKEN environment variable, or") 
        print("3. Login with 'az login' and ensure Azure CLI is installed")
        exit(1)

# Removed unused imports: requests, json, pprint, APIStatusError, SynapseTokenProvider
 
base_url = "https://api.fabric.microsoft.com/v1/workspaces/b1a1dad3-61f0-4438-be14-1651717fcaf7/dataagents/0f1f59d2-4e4c-411a-aee0-2bbc790e7623/aiassistant/openai"
question = "What is the count of orders?"

# Create OpenAI Client
class FabricOpenAI(OpenAI):
    def __init__(
        self,
        api_version: str ="2024-05-01-preview",
        **kwargs: t.Any,
    ) -> None:
        self.api_version = api_version
        default_query = kwargs.pop("default_query", {})
        default_query["api-version"] = self.api_version
        super().__init__(
            api_key="",
            base_url=base_url,
            default_query=default_query,
            **kwargs,
        )
    
    def _prepare_options(self, options: FinalRequestOptions) -> None:
        headers: dict[str, str | Omit] = (
            {**options.headers} if is_given(options.headers) else {}
        )
        options.headers = headers
        headers["Authorization"] = f"Bearer {auth_token}"
        if "Accept" not in headers:
            headers["Accept"] = "application/json"
        if "ActivityId" not in headers:
            correlation_id = str(uuid.uuid4())
            headers["ActivityId"] = correlation_id

        return super()._prepare_options(options)

# Pretty printing helper
def pretty_print(messages):
    print("---Conversation---")
    for m in messages:
        print(f"{m.role}: {m.content[0].text.value}")
    print()

fabric_client = FabricOpenAI()
print(f"Asking: {question}")

# Create assistant
assistant = fabric_client.beta.assistants.create(model="not used")
# Create thread
thread = fabric_client.beta.threads.create()
# Create message on thread
message = fabric_client.beta.threads.messages.create(thread_id=thread.id, role="user", content=question)
# Create run
run = fabric_client.beta.threads.runs.create(thread_id=thread.id, assistant_id=assistant.id)

# Wait for run to complete (avoid indefinite loop)
terminal_states = {"completed", "failed", "cancelled", "requires_action"}
poll_interval = 2
timeout_seconds = 300  # Adjust based on expected workload
start_time = time.time()

while run.status not in terminal_states:
    if time.time() - start_time > timeout_seconds:
        raise TimeoutError(f"Run polling exceeded {timeout_seconds} seconds (last status={run.status})")
    run = fabric_client.beta.threads.runs.retrieve(
        thread_id=thread.id,
        run_id=run.id,
    )
    print(f"Status: {run.status}")
    time.sleep(poll_interval)

if run.status != "completed":
    print(f"Run finished with status: {run.status}")

# Print messages
response = fabric_client.beta.threads.messages.list(thread_id=thread.id, order="asc")
pretty_print(response)

# Delete thread
fabric_client.beta.threads.delete(thread_id=thread.id)