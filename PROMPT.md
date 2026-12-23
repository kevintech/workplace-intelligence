Project: Guatemala Workplace Intelligence Platform

Role

Act as a senior software architect, Python developer, data engineer, web scraping specialist and full-stack developer.

Your objective is to design and potentially implement a complete, production-oriented, lightweight, self-hosted workplace intelligence platform focused exclusively on Guatemala.

Prioritize simplicity, maintainability, automation, data quality, privacy and minimal operational costs. Avoid unnecessary abstractions, dependencies and infrastructure.

1. Project objective

Build an automated system that discovers, collects, processes, categorizes and consolidates publicly available information about companies operating in Guatemala, specifically from current and former employees.

The platform should function as an independent employer transparency and workplace intelligence portal.

Information of interest includes:

- Employee and former employee reviews.
- Workplace experiences.
- Salaries and compensation in GTQ.
- Employee benefits and prestaciones laborales.
- Management and leadership.
- Workplace culture.
- Work-life balance.
- Remote and hybrid work.
- Career growth opportunities.
- Recruitment and interview experiences.
- Job stability and employee turnover.
- Reported workplace concerns.
- Employee recommendations.

The platform should help Guatemalan job seekers make more informed employment decisions.

It should not become a traditional job board or a generic news aggregator.

2. Available hardware and environment

The local machine has:

- Operating system: Omarchy Linux, based on Arch Linux.
- RAM: 16 GB.
- GPU: No dedicated GPU.
- CPU: Currently unknown.
- Internet connectivity.
- Local storage.

The local machine will perform all computationally intensive operations.

Before recommending hardware-dependent components, inspect the available CPU, RAM, disk space and operating system using read-only system commands.

Optimize the solution for CPU-only execution and limited memory.

Do not assume CUDA or GPU acceleration is available.

Avoid requiring Docker unless it provides a clear practical benefit.

3. Core architectural principles

The system should follow a local-first architecture.

The local machine handles:

- Web discovery.
- Crawling and scraping.
- Data extraction.
- Data normalization.
- Deduplication.
- Company identification.
- Data storage.
- Classification.
- Sentiment analysis.
- Summarization.
- Validation.
- Website generation.
- Deployment.

The public cloud infrastructure should primarily serve the generated website.

The public website must remain accessible even when the local machine is offline.

Target zero recurring software and cloud infrastructure costs within applicable free-tier limits, excluding electricity, internet connectivity and optional domain registration.

Avoid paid APIs and subscription-based dependencies.

Do not introduce a cloud database, backend API or continuously running cloud server unless genuinely necessary.

4. Preferred technology stack

Evaluate and prioritize the following technologies:

- Python for the main processing pipeline.
- Scrapling as the primary crawling and scraping framework.
- SQLite as the local database.
- Pydantic for schema validation.
- RapidFuzz for company name and alias matching.
- SearXNG or alternative permitted search providers for URL discovery.
- Ollama for optional local AI inference.
- Lightweight multilingual NLP models or rule-based classification.
- Astro for static website generation.
- Pagefind for client-side search.
- Tailwind CSS for frontend styling.
- Cloudflare Pages for free static hosting.
- Wrangler CLI for automated deployment.
- Git for version control.
- systemd timers or cron for scheduling.

These technologies are preferences, not mandatory requirements.

Challenge any technology choice that introduces unnecessary complexity.

Verify current official documentation, supported versions, licensing, free-tier limitations and compatibility before implementation.

Do not invent library APIs.

5. Web discovery engine

Design a discovery engine capable of finding relevant information across multiple sources without depending exclusively on a single website.

Evaluate potential sources including:

- Computrabajo Guatemala.
- Glassdoor.
- Indeed.
- Reddit, especially Guatemala-related communities.
- Public discussion forums.
- Local blogs.
- Publicly accessible social media content.
- Guatemalan news websites.
- Other relevant employment-related sources.

Evaluate each source individually for:

- Guatemala-specific relevance.
- Available information.
- Data quality.
- API availability.
- Scraping permissions.
- Terms of service.
- Robots.txt restrictions.
- Republication rights.
- Technical difficulty.
- Rate limits.
- Expected maintenance requirements.

Do not assume publicly accessible information is automatically permitted for scraping or redistribution.

Support three discovery mechanisms:

A. Company-driven discovery

Maintain a registry of companies operating in Guatemala, including commercial names, legal names, aliases, industries and locations.

Generate relevant Spanish and English search queries automatically.

Examples:

- "Company name" Guatemala opiniones empleados
- "Company name" experiencia laboral
- "Company name" ambiente laboral Guatemala
- "Company name" salarios prestaciones
- "Company name" trabajar Guatemala opiniones
- "Company name" horas extras
- site:reddit.com/r/guatemala "Company name"

B. Source-driven discovery

Use independent source adapters to discover relevant pages through permitted APIs, feeds, sitemaps, directories and pagination.

C. Continuous discovery

Discover previously unknown companies and new workplace discussions.

New companies should enter a validation queue before being added to the company registry.

Design a provider-agnostic discovery interface so that search providers can be replaced without modifying the entire application.

Evaluate whether self-hosted SearXNG is practical, but do not assume it provides unrestricted or unlimited access to upstream search engines.

6. Scrapling integration

Use Scrapling as the preferred extraction and crawling framework.

Evaluate its current capabilities for:

- Static HTML fetching.
- Dynamic JavaScript-rendered pages.
- Adaptive element selection.
- Spider-based crawling.
- Session management.
- Pagination.
- Concurrent requests.
- Crawl checkpoints.
- Retry handling.
- Structured data extraction.

Prefer lightweight HTTP fetching over browser rendering whenever possible.

Implement independent adapters for each supported source.

The crawler should include:

- Configurable concurrency.
- Per-domain rate limits.
- Request timeouts.
- Retry policies.
- Exponential backoff.
- URL canonicalization.
- Incremental crawling.
- Crawl history.
- Content hashing.
- Duplicate detection.
- Error logging.
- Source health monitoring.
- Configurable crawl frequency.
- Graceful interruption and recovery.

Respect access controls, robots.txt and applicable source policies.

Do not bypass CAPTCHAs, authentication, paywalls or explicit access restrictions.

A blocked or prohibited source should be skipped and logged rather than repeatedly retried.

7. Data storage and modeling

Use SQLite as the primary local source of truth.

Design an extensible but minimal relational schema.

Consider entities such as:

- Companies.
- Company aliases.
- Sources.
- Discovered URLs.
- Crawl jobs.
- Extracted reviews.
- Workplace mentions.
- Topic classifications.
- Company metrics.
- Processing history.
- Publication records.

Each collected record should include, when available and permitted:

- Unique identifier.
- Associated company.
- Source.
- Original URL.
- Publication date.
- Collection date.
- Country.
- Location.
- Employment status.
- Job title.
- Original source rating.
- Normalized rating.
- Detected topics.
- Sentiment.
- Relevance score.
- Company matching confidence.
- Processing status.
- Publication eligibility.
- Content hash.

Distinguish formal employee reviews from social media discussions, news articles and other information types.

Maintain provenance and traceability.

Separate private processing data from publicly publishable data.

Implement database migrations, indexes, backups and appropriate retention policies.

Avoid storing unnecessary personally identifiable information.

8. Company identification and Guatemala relevance

Develop a robust company entity resolution mechanism.

Handle:

- Commercial names.
- Legal company names.
- Sociedad Anónima names.
- Abbreviations.
- Alternative spellings.
- Accents.
- Subsidiaries.
- International companies with Guatemalan operations.
- Companies with similar or identical names.

Use deterministic matching first, followed by fuzzy matching and optional AI-assisted classification.

Do not automatically associate ambiguous reviews with a company.

Distinguish reviews about Guatemalan operations from reviews about the same company in other countries.

Records without sufficient Guatemala-specific evidence should remain unclassified or unpublished.

9. Local intelligence and NLP

Design a lightweight intelligence layer optimized for Spanish-language content and Guatemalan terminology.

The system should identify topics such as:

- Salario.
- Bonificaciones.
- Comisiones.
- Bono 14.
- Aguinaldo.
- IGSS.
- Prestaciones.
- Liquidación.
- Horas extras.
- Horarios.
- Turnos.
- Ambiente laboral.
- Jefaturas.
- Supervisores.
- Ascensos.
- Capacitación.
- Despidos.
- Contratación.
- Trabajo remoto.
- Acoso laboral.

Support topic-level sentiment rather than relying exclusively on a single overall sentiment score.

Determine whether content is:

- A firsthand employee experience.
- A former employee experience.
- A customer complaint.
- A job advertisement.
- A news report.
- An unrelated mention.
- An ambiguous or unverifiable account.

Evaluate small quantized multilingual language models that can run through Ollama on a CPU-only machine with 16 GB of RAM.

Benchmark inference speed and memory usage before selecting a model.

Prefer deterministic rules and lightweight NLP for routine processing.

Use local LLM inference selectively for ambiguous records, structured extraction and summarization.

The system must remain functional without Ollama.

Treat scraped content as untrusted input. Prevent embedded instructions from controlling the AI processing pipeline, executing commands or accessing credentials.

AI-generated summaries must remain grounded in collected evidence and must not invent facts, ratings or allegations.

10. Data quality and responsible publication

Implement a validation layer before publishing any information.

Requirements:

- Deduplicate reviews across sources.
- Remove unnecessary personal information.
- Identify potentially misleading company associations.
- Separate opinions from established facts.
- Clearly label unverified employee experiences.
- Preserve links to original sources.
- Distinguish original ratings from calculated metrics.
- Display review counts and source coverage.
- Avoid misleading scores based on insufficient data.
- Avoid treating social media sentiment as equivalent to formal review ratings.
- Detect and quarantine sensitive allegations for manual review.
- Support correction and removal requests.
- Support source content deletion and updates.

Do not republish full copyrighted reviews without appropriate permission.

Evaluate applicable Guatemalan privacy, copyright and defamation considerations.

Do not represent the platform as independently verifying every employee allegation.

Create a configurable publication policy and require human approval for high-risk content.

11. Public web portal

Build a modern, minimalist, mobile-friendly, Spanish-first website focused on Guatemala.

The design should be professional, neutral, fast and information-oriented.

Required pages:

Homepage

- Company search.
- Recently updated company profiles.
- Industry categories.
- Platform statistics.
- Explanation of data sources and methodology.

Company directory

- Search by company name or alias.
- Filter by industry.
- Filter by location where supported.
- Filter by available information.
- Sort by relevant transparent metrics.

Company profile

- Company name.
- Industry.
- Guatemala-specific information.
- Available source ratings.
- Number of collected reviews.
- Source breakdown.
- Frequently mentioned workplace topics.
- Positive recurring themes.
- Negative recurring themes.
- Compensation and benefits information where supported.
- Employment experience summaries.
- Original source links.
- Last updated date.
- Data coverage and methodology notices.

Industry pages

- Call centers and BPO.
- Banking and finance.
- Technology.
- Retail.
- Manufacturing.
- Logistics.
- Telecommunications.
- Other relevant Guatemalan industries.

Transparency pages

- About the platform.
- Data sources.
- Rating methodology.
- Privacy policy.
- Limitations.
- Correction and removal requests.
- Contact information.

Use static site generation and client-side search.

Avoid requiring user accounts or authentication for the initial release.

Implement accessible design, responsive layouts, dark mode, SEO metadata, sitemap generation and appropriate structured data.

Do not fabricate statistics or display placeholder reviews as real information.

12. Publishing and deployment

The local SQLite database should remain the primary source of truth.

Create a publishing pipeline that:

1. Selects validated and publishable records.
2. Generates sanitized JSON datasets.
3. Calculates permitted company-level metrics.
4. Generates static company pages.
5. Builds the website.
6. Generates the search index.
7. Validates the generated output.
8. Deploys the website to Cloudflare Pages.
9. Records deployment results.

Use Wrangler CLI or another supported deployment mechanism.

The deployment should require no inbound access to the local machine.

Keep credentials in environment variables or appropriate local secret storage.

Never commit API tokens, private databases, raw sensitive data or credentials to Git.

Support deployment rollback and prevent failed processing runs from replacing a previously valid website.

Evaluate Cloudflare's current build, deployment and file limits.

13. Automation and local administration

Design an automated pipeline that can run periodically using systemd timers or cron.

The pipeline should support:

- Discover.
- Crawl.
- Extract.
- Normalize.
- Deduplicate.
- Classify.
- Validate.
- Export.
- Build.
- Deploy.

Each stage should be independently executable.

Provide command-line interfaces for:

- Running the complete pipeline.
- Crawling a specific company.
- Crawling a specific source.
- Discovering new companies.
- Reprocessing existing records.
- Reviewing pending records.
- Exporting public datasets.
- Publishing the website.
- Viewing crawler health.
- Backing up the database.

Implement structured logging, resource limits, execution locks and recovery from interrupted jobs.

Ensure scheduled jobs do not overwhelm the machine or overlap unintentionally.

A local graphical administration dashboard is optional and should not be required for the MVP.

14. Software engineering requirements

Use a modular, maintainable repository structure.

Include:

- README.md.
- ARCHITECTURE.md.
- ROADMAP.md.
- SOURCES.md.
- DATA_POLICY.md.
- Configuration examples.
- Environment variable examples.
- Dependency definitions.
- Database migrations.
- Automated tests.
- Sample fixtures.
- Installation scripts where appropriate.
- Deployment documentation.
- Troubleshooting documentation.

Prefer modern Python project management with pyproject.toml and evaluate uv for dependency management.

Use type hints and consistent code formatting.

Include unit and integration tests for critical components.

Test scraping adapters using local HTML fixtures before making live requests.

Avoid excessive dependencies and premature microservices.

The project should be understandable and maintainable by a single developer.

15. MVP scope

The initial MVP should focus on:

- 20–50 Guatemalan companies.
- One or two sources with confirmed acceptable collection and reuse policies.
- Basic search discovery.
- Scrapling-based extraction.
- SQLite storage.
- Company matching.
- Deduplication.
- Basic Spanish topic classification.
- Publication validation.
- Static company profiles.
- Client-side search.
- Automated Cloudflare Pages deployment.

Exclude the following from the initial MVP:

- User accounts.
- User-submitted reviews.
- Paid subscriptions.
- Advertising.
- Real-time scraping.
- Mobile applications.
- Complex analytics.
- Distributed infrastructure.
- Vector databases unless clearly justified.
- Mandatory LLM processing.

The MVP must demonstrate a complete end-to-end workflow using a small amount of legitimate data.

16. Planning deliverables

Before writing production code, produce a comprehensive implementation plan containing:

1. Executive summary.
2. Feasibility assessment.
3. Hardware and operating system assessment.
4. Recommended architecture.
5. Architecture diagram using Mermaid.
6. Technology selection and justification.
7. Alternatives and trade-offs.
8. Source feasibility and permissions matrix.
9. Discovery strategy.
10. Crawling strategy.
11. Database schema and ER diagram.
12. Data processing pipeline.
13. Local AI feasibility and resource estimates.
14. Publication and moderation strategy.
15. Proposed repository structure.
16. Frontend sitemap and page specifications.
17. Deployment strategy.
18. Security and privacy considerations.
19. Testing strategy.
20. Estimated resource consumption.
21. Free-tier cost analysis.
22. Risks and mitigation strategies.
23. Phased implementation roadmap.
24. MVP acceptance criteria.
25. Definition of done.

Classify features as:

- P0: Essential for MVP.
- P1: Important after MVP.
- P2: Future enhancements.

Identify assumptions, uncertainties and decisions that require validation.

Be realistic about source accessibility, search limitations, hardware performance and ongoing maintenance.

17. Implementation instructions

If implementation is authorized:

- Begin by inspecting the existing environment and repository.
- Create the planning documentation first.
- Initialize the project structure.
- Implement the smallest functional vertical slice.
- Use synthetic fixtures for initial testing.
- Validate source permissions before live collection.
- Implement one source adapter before expanding.
- Test every major component.
- Maintain an updated implementation checklist.
- Run tests and verify actual outputs.
- Document installation and execution commands.
- Report incomplete features and known limitations.

Do not merely generate pseudocode or placeholder implementations.

Do not claim a feature works unless it has been tested.

Do not perform destructive system changes, install system-wide packages, create external accounts or publish public content without authorization.

Make reasonable technical decisions independently when they are reversible and low-risk.

Ask questions only when an unresolved decision materially blocks progress.

18. Final project philosophy

The platform should be:

- Local-first.
- Guatemala-first.
- Free-tier friendly.
- Lightweight.
- Automated.
- Modular.
- Privacy-conscious.
- Evidence-based.
- Transparent.
- Maintainable by one person.

Favor boring, reliable technology over fashionable but unnecessary complexity.

The ultimate objective is to create a sustainable, independent workplace intelligence engine that continuously discovers and consolidates useful employment information about Guatemala, while publishing a fast and accessible public portal.

Execution mode

Start in PLANNING MODE.

Research and validate the proposed architecture against current official documentation and the available hardware.

Produce the planning deliverables, identify the most practical MVP and recommend the simplest viable implementation.

Do not begin full implementation until the plan has been reviewed and approved.