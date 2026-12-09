ID	Requirement	Proposed acceptance criteria
NFR-01	Performance	Median response latency below 10 seconds on a warmed environment
NFR-02	SQL validity	At least 98% of supported benchmark queries produce valid SQL
NFR-03	Analytical accuracy	At least 90% correct results on the benchmark
NFR-04	Security	All defined malicious SQL test cases must be blocked
NFR-05	Domain routing	At least 95% correct routing
NFR-06	Groundedness	At least 95% of benchmark responses contain supported claims
NFR-07	Maintainability	Modular code, type hints and documentation
NFR-08	Reproducibility	Dependencies managed through uv.lock
NFR-09	Query limits	Default maximum of 1,000 returned rows
NFR-10	Timeout	Default 30-second SQL execution budget with cancellation handling
NFR-11	Agent reliability	Maximum two SQL repair attempts per request
NFR-12	Privacy	No credentials or unrestricted sensitive data in logs
NFR-13	Testability	Mock LLM and database clients supported
NFR-14	Portability	Docker-compatible backend
NFR-15	Observability	Request IDs, execution duration and error tracking
NFR-16	Data governance	Access limited to approved analytical tables and views