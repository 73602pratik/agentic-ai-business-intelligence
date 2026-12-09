# ADR-001 — Backend Architecture and Technology Selection

Status: Accepted as the initial design baseline

## Context

The project requires a maintainable, secure and extensible AI-powered business intelligence backend for a three-member development team.

## Decisions

### FastAPI

Selected for typed API development, asynchronous capabilities, OpenAPI documentation and compatibility with AI workflows.

### Modular Monolith

Selected instead of microservices to reduce infrastructure complexity and simplify development, debugging and deployment.

### uv

Selected for Python dependency management, virtual environment management and reproducible dependency resolution.

### LangGraph

Selected for controlled AI workflow orchestration, state management, conditional routing and bounded execution.

### Hybrid Text-to-SQL

Approved SQL templates will handle known business questions. LLM-generated SQL will handle supported complex analytical requests.

### Semantic Layer

Business metrics, approved dimensions, relationships and analytical definitions will be centralized.

### Deterministic SQL Validation

SQL validation and authorization will be enforced using deterministic application logic and restricted database permissions.

### Databricks

Selected as the analytical data platform, subject to workspace capabilities and permissions.

### PostgreSQL

Selected for users, conversations, messages, query metadata and persistent application state.

### LLM Gateway

The backend will support configurable model providers without tightly coupling agents to one provider.

### Independent Backend

Backend development, dependencies, testing and deployment will remain independent of the Next.js frontend.

## Deferred Technologies

- Kubernetes
- Microservices
- Kafka
- Redis
- Dedicated vector databases
- Databricks Genie integration

These technologies may be introduced when justified by measurable application requirements.

## Consequences

The architecture provides explicit module boundaries, predictable security controls and straightforward development workflows. Additional application services must be implemented for authentication, persistence, orchestration and testing.

## Open Decisions

- Databricks workspace and SQL warehouse capabilities
- Available LLM endpoints
- Authentication provider
- Final business metric definitions
- Deployment environment and operational budgets