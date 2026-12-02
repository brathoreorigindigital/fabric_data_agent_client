"""Client for querying Microsoft Fabric Data Agents through their MCP endpoints."""

from typing import Optional

from azure.core.credentials import TokenCredential
from azure.identity import InteractiveBrowserCredential
from mcp import ClientSession
from mcp.client.streamable_http import httpx2, streamable_http_client


FABRIC_SCOPE = "https://api.fabric.microsoft.com/.default"


class FabricDataAgentMcpClient:
    """Query a published Fabric Data Agent using MCP over streamable HTTP."""

    def __init__(
        self,
        data_agent_url: str,
        tenant_id: str,
        credential: Optional[TokenCredential] = None,
    ):
        if not data_agent_url:
            raise ValueError("data_agent_url is required")
        if not tenant_id:
            raise ValueError("tenant_id is required")

        self.data_agent_url = data_agent_url
        self.credential = credential or InteractiveBrowserCredential(
            tenant_id=tenant_id
        )

    async def ask(self, question: str) -> str:
        """Send a question to the agent's advertised MCP tool and return its text."""
        if not question or not question.strip():
            raise ValueError("Question cannot be empty")

        token = self.credential.get_token(FABRIC_SCOPE)
        headers = {"Authorization": f"Bearer {token.token}"}

        async with httpx2.AsyncClient(headers=headers) as http_client:
            async with streamable_http_client(
                self.data_agent_url, http_client=http_client
            ) as (read_stream, write_stream, _):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    if not tools.tools:
                        raise RuntimeError("The data agent advertised no MCP tools")

                    tool = tools.tools[0]
                    properties = tool.inputSchema.get("properties", {})
                    if not properties:
                        raise RuntimeError(
                            f"MCP tool {tool.name!r} has no input properties"
                        )

                    required = tool.inputSchema.get("required", [])
                    question_argument = next(
                        (name for name in required if name in properties),
                        next(iter(properties)),
                    )
                    result = await session.call_tool(
                        tool.name, {question_argument: question}
                    )

        text_parts = [
            item.text
            for item in result.content
            if getattr(item, "type", None) == "text"
        ]
        response = "\n".join(text_parts).strip()

        if result.isError:
            raise RuntimeError(response or "The data agent returned an MCP error")
        if not response:
            raise RuntimeError("The data agent returned no text content")

        return response
