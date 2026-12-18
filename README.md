3. Responsibility of each backend module
Folder	Responsibility	Technology
api/	Receive HTTP requests and return responses	FastAPI
core/	Configuration, logging and exceptions	Pydantic Settings
agents/	Intelligent business decisions	LangChain
orchestration/	Control agent execution flow	LangGraph
semantic/	Approved business knowledge	Python, YAML
query_engine/	Plan, generate, validate and execute SQL	SQLGlot, SQL
llm/	Communicate with different AI models	Databricks, Ollama
integrations/	External platform connections	Databricks SDK/connectors
tools/	Controlled capabilities exposed to agents	Python
services/	Application-level business logic	Python
memory/	Contextual conversation handling	PostgreSQL, LangGraph
security/	Access control and security policies	Python
database/	Application database models and connections	SQLAlchemy
repositories/	Database CRUD operations	SQLAlchemy
schemas/	Typed request and response models	Pydantic
observability/	Tracing, auditing and monitoring	MLflow, OpenTelemetry
migrations/	Database schema version control	Alembic
evaluations/	Measure AI performance and accuracy	MLflow, Python
tests/	Functional and security testing	Pytest