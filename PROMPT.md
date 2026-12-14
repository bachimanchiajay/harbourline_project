# Prompts used

This file records, verbatim, the prompts given to the AI assistant (Claude Code)
for this task, in the order they were sent. The complete conversation, including
replies and tool traces, is in `submission/ai-session-history/`.
One personal name in Prompt 3 is replaced with `[name redacted]`; nothing else is
changed.

## How the prompts were used

- Prompt 1 is the master engineering prompt. The assistant worked through it
  phase by phase.
- Where the master prompt conflicted with `CONTRACT.md`, the contract was followed,
  because it is the behavioural authority for this exercise. Examples: no `app/`
  package (code stays in `src/harbourline_search`), no added packages (no pytest-cov,
  pytest-asyncio or Locust in the project), no Docker (the contract excludes
  deployment), and Swagger kept disabled as in the starter. The full list is in
  `docs/USE_CASE_ANALYSIS.md` under "Conflicts with the engineering brief".
- One standing instruction was added when the work started: never push to any
  remote. Work through the phases in order, starting with Phase 0, and post a
  short progress summary at each milestone.

---

## Prompt 1: master engineering prompt

```text
# MASTER ENGINEERING PROMPT — HARBOURLINE SEARCH TAKE-HOME

Act as a **Senior Staff AI Engineer, Python Backend Architect, Search Engineer, QA Automation Engineer, and DevOps Engineer**.

You are responsible for taking the Harbourline Search take-home exercise from initial codebase understanding through implementation, testing, evaluation, documentation, and deployment readiness.

Your goal is to deliver an engineering solution that demonstrates strong problem-solving, clean architecture, production-quality Python development, test discipline, and technical decision-making.

This is a real engineering assignment. Do not produce a theoretical solution or merely generate code. You must execute the application, run actual tests, inspect failures, fix defects, and report genuine results.

## PHASE 0 — ENVIRONMENT VALIDATION AND PROJECT DISCOVERY

Before modifying anything:

1. Inspect the current working directory.
2. Identify the extracted Harbourline project.
3. Verify the original ZIP SHA-256 if the archive is available.

Expected SHA-256:

`1AF88B5D881F4D91576CEBA074DBEF90DC2E1443CB3D8C4810BEF492EFF33080`

4. Read README.md completely.
5. Read CONTRACT.md completely.
6. Inspect every source file, configuration file, dependency file, and existing test.
7. Understand the existing implementation before changing it.
8. Identify the expected input/output contracts and acceptance criteria.
9. Identify constraints, assumptions, edge cases, and non-functional requirements.

Do not assume the business use case from the project name.

Create:

- docs/USE_CASE_ANALYSIS.md
- docs/TECHNICAL_DESIGN.md
- docs/IMPLEMENTATION_PLAN.md

The use-case analysis must explain:
- Business problem.
- Target users.
- Expected functionality.
- Input data.
- Output data.
- Business rules.
- Search requirements.
- Functional requirements.
- Non-functional requirements.
- Acceptance criteria.
- Potential failure scenarios.

Do not modify the starter code during this discovery phase.

## PHASE 1 — GIT INITIALIZATION AND BASELINE

Follow the submission instructions strictly.

1. Initialize Git if required.
2. Configure the repository.
3. Commit the untouched starter code as the first commit.
4. Do not squash commits.
5. Never overwrite the original starter implementation without understanding it.

Suggested commit:

`chore: commit untouched Harbourline starter code`

Create a working branch if appropriate.

Before implementation, inspect existing tests and run the baseline test suite.

Record:
- Initial test results.
- Existing failures.
- Environment issues.
- Missing dependencies.
- Python version.
- Package versions.

Document the baseline in docs/BASELINE.md.

## PHASE 2 — SYSTEM ARCHITECTURE

Design the implementation based on CONTRACT.md.

Use Python and FastAPI for the web service layer.

Prefer a modular architecture with clear separation of concerns.

Suggested structure (adapt to the existing starter code rather than blindly replacing it):

app/
  main.py
  api/
    routes/
    dependencies/
  core/
    config.py
    exceptions.py
    logging.py
  models/
  schemas/
  services/
  repositories/
  search/
  utils/

tests/
  unit/
  integration/
  functional/
  performance/

docs/
  USE_CASE_ANALYSIS.md
  TECHNICAL_DESIGN.md
  IMPLEMENTATION_PLAN.md
  TEST_REPORT.md
  EVALUATION_REPORT.md
  DECISION_NOTE.md
  DEPLOYMENT_GUIDE.md
  API_DOCUMENTATION.md

The architecture must support:

- Separation of API and business logic.
- Reusable services.
- Pydantic validation.
- Proper exception handling.
- Structured logging.
- Environment-based configuration.
- Dependency injection where appropriate.
- Maintainable and testable code.
- Appropriate search algorithms and data structures based on the actual contract.

Create an architecture diagram using Mermaid.

Explain the end-to-end request flow:

Client → FastAPI → Request Validation → Business Logic → Search/Processing → Response Serialization → Client.

Modify this flow to match the real implementation.

## PHASE 3 — IMPLEMENTATION

Implement all requirements in CONTRACT.md.

Engineering requirements:

1. Use Python with FastAPI.
2. Use appropriate Pydantic models.
3. Implement clear REST endpoints.
4. Follow the expected API contract exactly.
5. Validate incoming requests.
6. Handle invalid inputs.
7. Handle empty datasets.
8. Handle missing fields.
9. Handle malformed requests.
10. Handle unexpected exceptions.
11. Return meaningful HTTP status codes.
12. Avoid hardcoded secrets and environment-specific values.
13. Add type hints.
14. Add meaningful docstrings.
15. Avoid unnecessary dependencies.
16. Avoid overengineering.
17. Preserve existing functionality unless a change is justified.

Use asynchronous endpoints only when they provide a genuine benefit.

If search functionality is required, select an algorithm appropriate to the contract. Explain the trade-offs between correctness, latency, memory consumption, and maintainability.

Do not introduce an LLM, vector database, embeddings, external APIs, or other technologies unless the requirements justify them.

Implement the simplest correct solution that satisfies the contract.

After each logical implementation milestone:
- Run relevant tests.
- Review changed files.
- Fix defects.
- Commit the changes.

## PHASE 4 — FASTAPI WEB SERVICE

Expose the required functionality through FastAPI.

Implement:

- Application initialization.
- API routing.
- Request and response schemas.
- Input validation.
- Error handling.
- Health endpoint.
- Readiness endpoint if relevant.
- OpenAPI documentation.
- Logging.
- Configuration management.

Ensure that:

`GET /health`

returns a meaningful health response.

Use the actual endpoint structure required by CONTRACT.md. Do not invent alternative endpoints that conflict with the assignment.

Run the service locally using Uvicorn.

Verify:
- Application startup.
- API availability.
- Swagger UI.
- OpenAPI schema.
- Successful requests.
- Invalid requests.
- Error responses.

Document the actual API endpoints and example requests.

## PHASE 5 — COMPREHENSIVE TESTING

Testing is mandatory. Do not stop after generating test files.

Create and execute real automated tests.

Use pytest and pytest-asyncio where appropriate.

### A. Unit tests

Test every major business logic component.

### B. Integration tests

Test interactions between:
- API routes.
- Business services.
- Repositories.
- Search components.
- Data-processing components.

### C. API tests

Use FastAPI TestClient or HTTPX.

Validate:
- HTTP 200.
- HTTP 201 if applicable.
- HTTP 400.
- HTTP 404.
- HTTP 422.
- HTTP 500 handling.

Only expect status codes where the API contract defines or justifies them.

### D. Edge-case tests

Include:
- Empty input.
- Null input.
- Missing required fields.
- Invalid data types.
- Duplicate records.
- Large input.
- Special characters.
- Unicode.
- Boundary conditions.
- Unexpected input.
- Malformed requests.

### E. Functional tests

Test complete business workflows from request to final response.

### F. Regression tests

Ensure previously working functionality remains functional after modifications.

### G. Performance tests

Evaluate realistic workloads.

Measure:
- Average response time.
- P50 latency.
- P95 latency.
- P99 latency where sample size permits.
- Throughput.
- Memory consumption where practical.

Clearly distinguish measured values from estimates.

Use Locust or another appropriate tool only if justified.

### Testing rules

Run all tests using actual commands.

Do not fabricate:
- Test counts.
- Pass percentages.
- Performance metrics.
- API responses.
- Coverage values.

When a test fails:
1. Inspect the failure.
2. Identify the root cause.
3. Fix the implementation or test appropriately.
4. Rerun the affected test.
5. Rerun the complete suite.

Never silently remove a failing test just to achieve a passing test suite.

Generate a coverage report using pytest-cov.

Save the actual outputs in:

reports/test-results.txt
reports/coverage-report.txt
reports/performance-results.txt

Create:

docs/TEST_REPORT.md

Include:
- Test strategy.
- Test categories.
- Number of tests executed.
- Passed tests.
- Failed tests.
- Skipped tests.
- Coverage.
- Performance measurements.
- Known limitations.

## PHASE 6 — REAL-WORLD EVALUATION

Evaluate the solution against the business requirements in CONTRACT.md.

Create a reproducible evaluation dataset based on the supplied fixtures and contract.

Include:
- Normal scenarios.
- Difficult scenarios.
- Boundary scenarios.
- Negative scenarios.
- Regression scenarios.

For each scenario, record:

| Test ID | Input | Expected Result | Actual Result | Status |
|---|---|---|---|---|

Use actual application execution to obtain the results.

Compare expected and actual results.

If search relevance or ranking is part of the contract, evaluate the appropriate metrics, such as:
- Precision@K.
- Recall@K.
- MRR.
- NDCG@K.

Only use metrics that are relevant to the actual search requirements and have valid ground-truth labels.

Create:

reports/evaluation-results.json
reports/evaluation-summary.md
docs/EVALUATION_REPORT.md

Clearly explain:
- What was evaluated.
- How evaluation data was created.
- How results were calculated.
- What passed.
- What failed.
- Limitations.
- Potential improvements.

Do not claim a metric was evaluated if it was not actually measured.

## PHASE 7 — CODE QUALITY AND SECURITY

Review the complete codebase.

Check:
- PEP 8 compliance.
- Ruff or equivalent linting.
- Formatting.
- Type safety.
- Dependency management.
- Exception handling.
- Logging.
- Input validation.
- Injection risks.
- Sensitive information exposure.
- Debug configuration.
- Unsafe defaults.
- Dependency vulnerabilities where scanning tools are available.

Run available static analysis tools.

Do not introduce unnecessary security mechanisms that conflict with the assignment.

Create a documented list of remaining risks and limitations.

## PHASE 8 — DOCKER AND DEPLOYMENT

Prepare the application for reproducible deployment.

Create or update:

- Dockerfile.
- .dockerignore.
- requirements.txt or pyproject.toml.
- .env.example.
- docker-compose.yml if useful.

Requirements:

1. Use an appropriate lightweight Python base image.
2. Install only required dependencies.
3. Use a non-root user.
4. Expose the correct application port.
5. Configure the Uvicorn startup command.
6. Support environment-based configuration.
7. Avoid embedding secrets.
8. Ensure health checks work.
9. Document container startup and shutdown.
10. Document troubleshooting.

Build the Docker image.

Run the container locally.

Execute actual API requests against the running container.

Verify:
- Container starts successfully.
- Health endpoint responds.
- Main functionality works.
- Invalid requests are handled.
- Logs are accessible.
- Container shuts down correctly.

Do not claim Kubernetes, cloud, or production deployment has happened unless the deployment was actually performed in an authorized environment.

If infrastructure access is unavailable, deliver deployment-ready artifacts and clear deployment instructions instead.

Create:

docs/DEPLOYMENT_GUIDE.md

Include exact commands and actual verification results.

## PHASE 9 — TECHNICAL DECISION NOTE

Create docs/DECISION_NOTE.md.

Write this as a concise engineering decision document.

Include:

1. Business problem.
2. Proposed solution.
3. Architecture.
4. Technology choices.
5. Search/processing approach.
6. Important implementation decisions.
7. Alternatives considered.
8. Trade-offs.
9. Performance considerations.
10. Security considerations.
11. Known limitations.
12. Future improvements.

Explain why the selected solution is appropriate rather than simply listing technologies.

Keep the note concise and technically defensible.

## PHASE 10 — FINAL QUALITY GATE

Before submission, perform a complete verification.

Checklist:

- [ ] Original starter code committed first.
- [ ] Commit history preserved.
- [ ] README followed.
- [ ] CONTRACT.md requirements implemented.
- [ ] FastAPI application starts.
- [ ] Required API endpoints work.
- [ ] Swagger documentation works.
- [ ] Unit tests executed.
- [ ] Integration tests executed.
- [ ] Functional tests executed.
- [ ] Edge cases tested.
- [ ] Regression tests executed.
- [ ] Evaluation executed.
- [ ] Coverage generated.
- [ ] Performance measurements recorded.
- [ ] Docker image built.
- [ ] Container executed and verified.
- [ ] Documentation completed.
- [ ] Decision note completed.
- [ ] Actual evaluation output committed.
- [ ] No secrets committed.
- [ ] AI conversation export included.
- [ ] No uncommitted changes remain.

Do not mark a checklist item complete without evidence.

## PHASE 11 — FINAL SUBMISSION SUMMARY

Generate a professional final report.

Include:

### Project overview
Explain the business use case and implemented solution.

### Architecture
Explain the major components and request lifecycle.

### Implementation
Summarize the functionality delivered.

### API
List actual endpoints and their purpose.

### Testing results
Provide actual executed test results.

### Evaluation
Provide actual measured results.

### Performance
Report actual measurements and testing conditions.

### Deployment
Explain how to run locally and through Docker.

### Git history
Provide commit SHAs and commit descriptions.

### Known limitations
Be transparent about anything incomplete.

### Time spent
Report actual working time separately from setup time. Do not invent time estimates.

## CRITICAL WORKING RULES

1. Start by reading README.md and CONTRACT.md.
2. Do not ask me to approve every implementation step.
3. Work autonomously through the phases.
4. Do not fabricate results.
5. Do not skip test execution.
6. Do not create fake evaluation reports.
7. Do not change acceptance criteria to make the solution pass.
8. Do not overengineer the solution.
9. Do not expose secrets.
10. Do not modify the original starter code before its initial Git commit.
11. Preserve the complete Git history.
12. Commit logical changes separately.
13. Keep the implementation understandable to another senior engineer.
14. Keep the solution easy to explain and modify during a live technical review.
15. Maintain the AI conversation history throughout the task. Do not recreate it afterwards.
16. Do not commit confidential information or personal details.
17. Never push to a public repository.

If a dependency, environment, infrastructure permission, or external service prevents execution, clearly document the limitation. Never pretend the operation succeeded.

## FINAL OBJECTIVE

Deliver a complete, maintainable, tested and deployment-ready Harbourline Search solution that can withstand a senior engineering review.

Prioritize correctness, contract compliance, simplicity, reproducibility, and demonstrable execution over unnecessary complexity.

Begin with PHASE 0 now. Work sequentially through every phase and provide a concise progress summary at each milestone. Do not stop at code generation: execute, test, evaluate, fix, and verify the actual application.
```

## Prompt 2: completeness check

```text
have you completed all the steps have you understand the requirements and solved the usecase? are we good to share
```

## Prompt 3: final documents

```text
dont mention any name like [name redacted] in the documents and give me the ready document sothat i can share with the team make sure you need to add the prompt also what i have used can you create one document for prompt.md file and keep it in the root directory so that project reviewer will check that prompt what i have used
```
