.PHONY: dev down logs mcp mcp-http

# Modern Docker Compose CLI (Docker v2+)
DOCKER_COMPOSE ?= docker compose

# Run environment
dev:
	$(DOCKER_COMPOSE) -f deploy/docker-compose.yml up --build

# Stop all containers
down:
	$(DOCKER_COMPOSE) -f deploy/docker-compose.yml down

# View logs
logs:
	$(DOCKER_COMPOSE) -f deploy/docker-compose.yml logs -f

# Run the ResearchMind MCP server over stdio (for Claude Desktop / Claude Code / IDE agents)
mcp:
	cd backend && python -m src.adapters.mcp.server

# Run the ResearchMind MCP server over streamable HTTP on port 8002
mcp-http:
	cd backend && python -m src.adapters.mcp.server --transport streamable-http --port 8002
