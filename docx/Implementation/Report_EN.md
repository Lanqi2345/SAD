# TripWise Design Refinement and Implementation Report

## 1. Summary

TripWise is an intelligent travel planning and management system for independent travelers. It reduces the work of finding guides, selecting attractions, calculating travel times, and repeatedly adjusting schedules. Users enter their destination, dates, interests, and travel pace, specify must-visit places and fixed activities, or let AI suggest arrangements. The system provides daily itineraries, map routes, partial replanning, and detailed guides. It combines personal needs with practical feasibility and leaves final confirmation to users.

Part II completed requirements analysis, architecture design, domain modeling, and interface prototypes. It established AI generation with independent programmatic validation and separation between drafts and confirmed plans. Development led to further changes: a predefined candidate whitelist limited place coverage and planning flexibility, while local vector retrieval added data preparation and index maintenance work. The current workflow therefore lets AI propose an initial itinerary, uses Amap to verify places and transport, and applies daily scheduling, constraint checks, and limited repair of problematic dates. Local vector retrieval no longer takes part in the main generation workflow. Attraction recommendations prioritize database and map searches, with web searches added when needed. Detailed guides are requested separately after users confirm itineraries, reducing unnecessary generation.

The project uses a web architecture with separate frontend and backend. The frontend changed from React to Vue 3, while the backend retained a modular FastAPI monolith. PostgreSQL stores business data and task states, and Docker Compose supports local deployment. Bailian, Amap, and Tavily provide model generation, geographic information, and web search. Personalized recommendation, itinerary generation, maps, partial replanning, plan confirmation, and detailed guides now form a working course prototype.

Three PoCs supported key design choices. In the itinerary comparison, AI and program collaboration reduced known hard conflicts from 33 to zero, but increased average generation time by about 48% and token use by about 73%. Hybrid recommendation returned nonempty results in all 24 tests, averaging 1.389 seconds. The task comparison showed that asynchronous execution greatly reduced request acceptance time, while independent workers provided better failure recovery. The team therefore retained programmatic validation, hybrid recommendation, and in-process asynchronous execution, leaving independent workers for a later upgrade.

During development, the team used ChatGPT and Codex for analysis, implementation, debugging, and testing. Human review, runtime logs, regression tests, and version control helped verify changes. Clear task scope and acceptance criteria improved AI-assisted development, but local changes could still make business rules inconsistent. Meeting hard constraints also did not guarantee a natural travel experience. Remaining issues include long generation times, information awaiting verification, limited differences between travel paces, and no automatic recovery after task interruption. Future work will improve models and prompts, reduce repeated transport queries and calculations, and improve geographic grouping and rest arrangements. User tests and failure recovery tests will help make the system more useful and reliable.

## 2. Refined Design

Building on the earlier design, this stage refined the system architecture and core workflows through prototype development and PoC studies. This chapter presents the logical, technology, and deployment architectures, explains module responsibilities and cooperation, describes key decisions, alternatives, and trade-offs, and summarizes the main changes since Part II.

### 2.1 Logical Architecture

![Updated TripWise logical architecture](assets/logical-architecture.png)

The backend continues to use a modular monolith. Recommendation, planning, guide generation, and shared support have clear responsibilities but belong to the same FastAPI application.

| Module | Main responsibilities |
| --- | --- |
| Web interface | Collect travel needs and attraction choices, display itineraries and maps, and support editing, locking, confirmation, and guide requests. |
| Recommendation service | Search PostgreSQL and Amap using interests and exclusions, and check candidate coverage. When coverage is insufficient, use Tavily to add web information. Extract place names with rules first and AI when needed, then verify, merge, and remove duplicates. |
| Planning service | Manage background generation tasks and shared call budgets. Call AI using needs, selected places, and existing itineraries; verify places and routes, schedule each day, check constraints, and perform targeted repair. |
| Plan management | Separate current drafts from confirmed itineraries and handle valid results, previews awaiting verification, and failures caused by hard conflicts. |
| Guide service | Start on user request after itinerary confirmation, check the version, obtain attraction information, and generate guides by day. Save and reuse daily results, support selected date ranges, and reuse valid dates. Some editing or validation-report expiry paths may still clear guides. |
| Shared support | Provide login and permissions, data access, basic administration, operation records, itinerary versions, task states, and shared external service adapters. |

The updated planning workflow is as follows:

1. Let AI propose an initial arrangement using travel conditions, selected places, and existing itineraries, without strictly limiting places to a predefined candidate whitelist.
2. Reuse known place identities and caches first. Use Amap to verify place identities, coordinates, and transport between neighboring activities. Save reliable matches to the database; retain an awaiting-verification label for incomplete matches, such as a reference building location.
3. Schedule activities by date, coordinating visit windows, transport, meals, fixed activities, and locked arrangements, together with reviewed opening information.
4. Apply shared rules to check overlaps, insufficient travel gaps, time limits, unexpected duplicates, and user constraints.
5. When repair is needed, send specific problems and affected dates to AI for at most two repair rounds, followed by verification and scheduling again. If the result remains unsuitable, try removing a limited number of optional activities while protecting must-visit places and fixed arrangements.
6. Save initial results that pass final checks as drafts. Send results awaiting verification or partial replanning results to preview and user confirmation. If hard conflicts cannot be resolved, fail and retain the original plan without silently writing incorrect results into the confirmed itinerary.

“Autonomous AI planning” means that the model can propose travel content and initial arrangements. It does not allow the model to decide that places or travel times are verified or to overwrite confirmed plans. Recommendation and planning also serve different purposes: recommendations offer places for users to browse and select, while planning is not strictly limited to that list.

### 2.2 Technology Architecture

![image-20261231165329377](assets/technology-architecture.png)

| Layer | Technologies and roles |
| --- | --- |
| Frontend | Vue 3, TypeScript, Ant Design Vue, and Vite handle interaction, state display, and builds. The Amap JavaScript SDK displays places and routes. |
| Web entry | Nginx serves static files and forwards business API and related map requests. |
| Backend | Python, FastAPI, and Uvicorn. Business APIs and asyncio background tasks run in the same process. Planning and guide tasks share a limit of two concurrent tasks per process. New tasks are rejected when running and waiting tasks total 12. Each guide task generates up to two days concurrently. |
| Data validation and access | Pydantic checks data structure; separate business rules check feasibility. SQLAlchemy handles data access and transactions, and Alembic manages database migrations. |
| Database | PostgreSQL 16 uses relational data and JSONB to store business objects, plan snapshots, Job states, places, and knowledge records. |
| Provider adapters | Interfaces such as httpx provide shared handling of external requests, timeouts, and budgets, reducing direct dependence on provider APIs. |
| External services | Amap provides POI and route data; Bailian models support planning, repair, and guides; Tavily adds candidate places and factual information when needed. |

Unlike Part II, local vector models and pgvector semantic retrieval no longer take part in the main itinerary generation workflow. The database image may still include pgvector, but this does not make local RAG part of the current planning workflow. Keeping planning, validation, and external service adapters separate helps maintain consistent rules and replace external services.

### 2.2.1 Runtime Limits and Consistency Boundaries

To control generation time and external service costs, the system limits model calls, token use, and task execution time. Planning allows at most two targeted repair rounds. It stops further attempts when a budget or time limit is reached and returns a result or failure reason. Detailed guides use separate tasks and budgets so that guide failures do not affect existing itineraries.

The system caches place, route, and recommendation results and limits concurrent tasks and map request rates to reduce repeated queries and pressure on external services. Task states are stored in the database for progress and result queries. However, tasks still execute inside the backend process. After a service restart, unfinished tasks are marked interrupted and users must start them again. Successfully generated daily guides can be reused in later requests.

The system checks itinerary constraints during generation, editing, and confirmation. Plans with hard conflicts cannot be confirmed. For information not fully verified, such as opening hours and booking requirements, it retains risk notices and requires users to acknowledge the risks. A confirmed plan therefore represents an arrangement accepted by the user; information that may change still needs checking before travel.

### 2.3 Deployment Architecture

![image-20261231165455167](assets/deployment-architecture.png)

The system uses Docker Compose for deployment on one host, with frontend services, the backend application, and the database running in three containers:

- Web container: Nginx serves frontend pages and forwards business requests to the backend, providing one entry point for users.
- API container: The FastAPI backend handles business requests, runs background generation tasks, and calls map, model, and web search services.
- Database container: PostgreSQL stores users, trips, plans, and task states. A separate data volume keeps data when containers are recreated.

The containers communicate over an internal network. The backend and database are not directly exposed by default. Browsers access the system through Nginx and load Amap components to display places and routes.

Managing the application and its dependencies together makes setup, integration testing, and demonstrations easier and reduces environment differences between devices. The current deployment focuses on prototype needs. Independent task execution, service scaling, and failure recovery can be improved as user numbers and reliability needs grow.

### 2.4 Key Design Decisions and Trade-offs

Based on team size, core business needs, and PoC results, the system balances architecture complexity, planning quality, response speed, and operating costs. The following table presents the main design questions, alternatives, and reasons and costs of the chosen options.

| Design question | Alternatives | Current decision, reasons, and costs |
| --- | --- | --- |
| Backend organization | Microservices; modular monolith | Retain a modular monolith to reduce deployment, debugging, and service communication costs, matching team size. Modules cannot currently scale independently, and a process failure may affect several functions. |
| Itinerary generation | Direct AI generation; whitelist-based planning; rule-only planning; autonomous AI planning followed by validation | Choose autonomous AI planning, programmatic verification and scheduling, and limited repair to balance flexibility and feasibility. PoC-01 compares reliability and costs. Additional checks and calls increase time. |
| Attraction recommendation and information access | Keyword search; AI on every request; local vector and web RAG; hybrid search with on-demand web access | Use PostgreSQL and Amap first, with Tavily when needed. This reduces unnecessary AI calls and vector index maintenance but still requires data quality, place matching, and coverage checks. PoC-02 compared keyword search, direct AI recommendation, and hybrid search, not local vector RAG directly. |
| Long-running tasks | Synchronous HTTP; in-process asynchronous execution with PostgreSQL; persistent queue with independent workers | Retain in-process asynchronous execution and database states for fewer components and fast request acceptance. PoC-03 shows better recovery with a persistent queue, making it a future upgrade. |
| Plan versions | Automatic overwrite; full history; current draft plus one confirmed plan | Separate drafts and confirmed plans so generation and replanning cannot directly change confirmed content. This is simpler than full history, but replaced confirmed plans cannot be fully traced back. |
| Itineraries and detailed guides | Automatic generation in sequence; on-demand guides after confirmation | Further separate guides from planning so users can view and adjust itineraries before requesting guides and reuse unchanged days. This requires tracking itinerary versions and guide validity. |

### 2.5 Design Change Log since Part II

| Change | Part II design | Part III refinement and implementation | Reasons and effects |
| --- | --- | --- | --- |
| Planning candidates | Build a candidate whitelist from basic candidates and selected places for AI. | AI proposes an itinerary, Amap verifies places, and the program schedules and validates it. | Reduce limits caused by candidate coverage and move place identity checks after proposal generation. |
| Place recommendation | Local vector semantic matching and two-source RAG. | Search PostgreSQL and Amap first, add Tavily when needed, and use rule extraction before AI assistance. | Simplify information preparation and retrieval and control calls. PoC-02 supports the hybrid strategy. |
| Validation and repair | Independent rule checks and limited feedback-based repair. | Define place verification, neighboring transport calculations, daily scheduling, shared checks, at most two repair rounds for affected dates, and limited removal of optional activities. | Turn the general design into a concrete workflow and clarify failure and preview outcomes. |
| Guide generation | Generate guides after a valid itinerary is ready. | Users request guides separately after confirmation. Generate, save, and reuse by day, although not every editing path recalculates only changed dates. | Reduce unused generation before users settle on plans and avoid repeated requests for unchanged days. |
| Frontend technologies | React, TypeScript, Ant Design. | Vue 3, TypeScript, Ant Design Vue, Vite. | Use the team's familiarity with Vue and Vite for development and builds to reduce learning and integration costs and improve prototype development efficiency. |
| Background tasks | In-process background execution with limited concurrency and database task states. | Implement asynchronous submission and state queries, compare execution options in PoC-03, retain in-process execution, and leave independent workers for later. | Reduce request acceptance time and keep deployment simple; service restarts may still interrupt tasks and require retries. |
| Deployment and external integration | Nginx, backend, and database, with planned local vector models and external interfaces. | Manage frontend, backend, and database containers with Docker Compose; connect Amap, Bailian, and Tavily; remove local vector retrieval from the main generation workflow. | Simplify runtime and information processing, clarify service roles, and ease deployment, integration, and maintenance. |
| User control | Separate drafts and confirmed plans, lock activities, and require final confirmation. | Implement lock protection, revision checks, and confirmation saving to prevent old results from overwriting new changes; validation rules still need further alignment. | Let users try changes and confirm plans while reducing the effects of automatic generation and concurrent editing on existing arrangements. |

## 3. Prototype and PoC

TripWise has a working web prototype covering travel input, itinerary generation, adjustment, confirmation, and guide generation. This chapter provides the repository, run instructions, and implementation scope. Chapter 4 presents the PoC designs and evaluation results.

### 3.1 Code Repository and Run Instructions

Project repository: https://github.com/Lanqi2345/SAD

The repository includes frontend and backend code, database migrations, basic attraction data, and deployment settings. Detailed instructions are in `RUN.md`. The system supports Docker Compose deployment and a development setup with local frontend and backend processes and a Docker database. The following steps describe container deployment.

Install Docker and Docker Compose and prepare API settings for Amap, Bailian, and on-demand web search before running the system.

**1. Get the code and prepare settings**

```powershell
git clone https://github.com/Lanqi2345/SAD.git
Set-Location SAD
Copy-Item .env.example .env
```

Fill in the database password and Amap, Bailian, and Tavily settings using `.env.example`. Amap provides place and route queries, Bailian supports planning, repair, and guides, and Tavily adds web information when needed.

**2. Build and start services**

```powershell
docker compose -f compose.yaml up -d --build --wait
```

This starts the frontend, backend, and database containers. The backend runs database migrations automatically to create or update the required structures.

**3. Import basic data on the first run**

```powershell
docker compose -f compose.yaml exec -T api python scripts/import_knowledge.py data/chengdu-catalog.json
docker compose -f compose.yaml exec -T api python scripts/import_knowledge.py data/shanghai-catalog.json
```

The basic data contains attractions and related knowledge for Chengdu and Shanghai. Environments with existing data do not need repeated initialization.

**4. Access the system**

After startup, open the following address in a browser:

```text
http://127.0.0.1:8080
```

The prototype runs locally and has no public access address yet. Other devices can get the repository and follow these steps to deploy it. Local development instructions and other settings are in `RUN.md`.

### 3.2 Prototype Scope

The prototype supports the core independent travel workflow: enter needs, generate an itinerary, view and adjust it, confirm the plan, and generate guides.

| Feature | Implemented content |
| --- | --- |
| Personal settings | Edit nicknames and set default daily start and end times, travel pace, interests, and other travel needs. |
| Trip management | Create trips, set dates and preferences, and view, adjust, and manage plans. |
| Personalized attraction recommendation | Search, add, and filter places based on interests and exclusions, allowing users to browse and select attractions. |
| Automatic itinerary generation | Generate daily itineraries using needs, selected places, and fixed activities; verify places, calculate transport, schedule activities, and perform limited repair. |
| Maps | Display daily activity locations, visit order, and routes to explain the spatial arrangement. |
| Partial adjustment and replanning | Adjust selected dates or activities, protect locked arrangements, and preview partial replanning results. |
| Draft and confirmed plan management | Edit drafts before confirmation. Automatically generated results do not directly overwrite confirmed content. |
| Detailed guides | Generate daily guides separately from confirmed itineraries, save successful results, and support retries and reuse of valid content. |

The prototype helps users plan trips, but some changing information, such as opening hours and booking requirements, may lack sufficient evidence and is marked as awaiting verification. Plans with hard conflicts cannot be confirmed. Users must understand and acknowledge other risks and check information that may change before travel. Account registration and login are not yet available in the prototype; personal settings mainly maintain nicknames and default preferences. The first version excludes flight, hotel, and ticket purchases, professional navigation, group collaboration, public guide sharing, and budget management. Transport planning mainly covers movement between attractions and does not fully include accommodation transfers. Automatic task recovery, multi-node deployment, and full history rollback are future extensions.

### 3.3 PoC Scope

This stage studied three key implementation questions:

| PoC | Evaluation scope |
| --- | --- |
| PoC-01: Itinerary generation architecture | Compare direct AI generation with AI and program collaboration in itinerary conflicts, generation time, and call costs. |
| PoC-02: Attraction recommendation strategy | Compare keyword search, direct AI recommendation, and hybrid search in response speed, result coverage, and calls. |
| PoC-03: Long-running task execution | Compare synchronous requests, in-process asynchronous execution, and independent workers in request acceptance, completion time, and failure recovery. |

These studies support current architecture choices and future improvements. Chapter 4 presents the detailed methods, results, and analysis.

## 4. PoC Evaluation

Three PoCs compared options for itinerary generation, attraction recommendation, and background task execution to support system design. The evaluation focused on feasibility, response speed, external call costs, and failure recovery.

### 4.1 Itinerary Generation: AI and Program Collaboration

Itinerary generation must balance personalization and feasibility. AI can organize travel content based on user needs, but its estimates of transport times, activity connections, and visit arrangements may conflict. This stage therefore compared two options. A used AI to generate complete itineraries directly. B added place and transport verification, programmatic scheduling, and constraint checks after the initial AI proposal, with at most two targeted repair rounds for dates with hard conflicts.

Both options used the same independent evaluation criteria to check activity overlaps, insufficient transport gaps, time limits, unexpected duplicates, and user constraints. Generation time and call costs were also recorded.

| Metric | A: Direct AI generation | B: AI and program collaboration |
| --- | ---: | ---: |
| Itineraries produced | 12/12 | 12/12 |
| Itineraries with known hard conflicts | 11/12 | 0/12 |
| Total known hard conflicts | 33 | 0 |
| Average generation time (seconds) | 31.929 | 47.220 |
| Average AI calls | 1.000 | 1.667 |

Both options produced itineraries, but 11 directly generated results had known hard conflicts. Programmatic validation and targeted repair reduced the total from 33 to zero, showing that map data and independent rule checks can improve schedule reliability.

This improvement had a cost: average generation time increased by about 48%, and token use rose by about 73%. The system therefore retains autonomous AI planning, programmatic verification and scheduling, and limited repair, while controlling costs through repair scope and call limits. Future work should reduce repeated queries and ineffective repair to shorten waiting times while preserving feasibility checks.

This evaluation mainly checked known hard constraints. Having no hard conflicts does not mean attraction grouping, travel pace, or rest arrangements meet user expectations. These experience factors need further evaluation.

### 4.2 Attraction Recommendation: Hybrid Search and On-Demand Web Access

Attraction recommendation must balance coverage, response speed, and call costs. This stage compared keyword search, direct AI recommendation, and hybrid search.

| Option | Method |
| --- | --- |
| A: Keyword search | Search PostgreSQL and Amap using interests, filter results, remove duplicates, and return places without AI calls. |
| B: Direct AI recommendation | AI recommends places, followed by Amap matching and filtering. Every request calls AI. |
| C: Hybrid search | Search PostgreSQL and Amap first. Use Tavily when candidates are insufficient, extract places with rules first and AI when needed, then verify and filter results. |

The evaluation covered eight need categories, with three runs per category for each option, giving 72 recommendation tests.

| Metric | A: Keyword search | B: Direct AI recommendation | C: Hybrid search |
| --- | ---: | ---: | ---: |
| Normal completions | 24/24 | 22/24 | 24/24 |
| Runs returning nonempty results | 21/24 | 21/24 | 24/24 |
| Average response time (seconds) | 1.027 | 9.787 | 1.389 |
| Average places retained | 8.750 | 3.292 | 8.875 |
| Tavily calls | 0 | 0 | 4 |
| AI calls | 0 | 24 | 1 |

Keyword search was fastest, but some needs received no recommendations. Direct AI recommendation took much longer on average and did not retain more places after matching and filtering. With only a few added web and model calls, hybrid search returned nonempty results in all 24 tests. Its average response time of 1.389 seconds was close to keyword search.

The system therefore searches first and accesses the web when needed. Database and map searches handle common needs, while external information fills coverage gaps, avoiding model calls for every recommendation.

Result counts and nonempty rates reflect basic coverage but do not directly show interest matching. Future evaluation should consider place relevance, invalid results, and the number of new valid places actually added by web search.

### 4.3 Long-Running Tasks: In-Process Asynchronous Execution and Future Reliability Upgrades

Itinerary generation involves model processing and repeated external queries and takes time. The system must quickly acknowledge requests and handle service interruptions during execution. This stage compared three architectures:

| Option | Execution method |
| --- | --- |
| A: Synchronous HTTP | Keep the request waiting and return results after completion. |
| B: In-process asynchronous execution with PostgreSQL | Save a task record and return its ID. Background tasks execute inside the backend process while users query progress and results. |
| C: PostgreSQL persistent queue with independent workers | Write tasks to a queue for workers to claim and execute. A lease mechanism allows tasks to be claimed again after interruption. |

To compare the architectures themselves, all options used simulated 20-second tasks with a concurrency limit of five. These settings differ from the prototype's actual task times and concurrency settings.

Results for 50 tasks submitted at the same time were:

| Metric | A: Synchronous HTTP | B: In-process asynchronous | C: Persistent queue and worker |
| --- | ---: | ---: | ---: |
| Mean of submission response P95 across three rounds (seconds) | 202.019 | 0.465 | 0.513 |
| Average task completion time (seconds) | 111.007 | 111.230 | 110.703 |

Both asynchronous options returned task IDs quickly and greatly reduced request acceptance time. Average completion times were similar, showing that asynchronous execution mainly improves interaction and task management rather than speeding up the tasks themselves.

Failure recovery tests compared task completion after service restarts:

| Failure scenario | A successes | B successes | C successes |
| --- | ---: | ---: | ---: |
| API restart | 0/24 | 9/24 | 24/24 |
| Worker restart | Not applicable | Not applicable | 24/24 |
| Restart of the relevant services and database together | 0/24 | 9/24 | 24/24 |

Independent workers completed all tasks in the tested scenarios, showing the recovery benefits of a persistent queue and task reclaiming. The in-process option recovered some waiting tasks, but running tasks could still be interrupted by service restarts.

Given team size and deployment costs, the prototype retains in-process asynchronous execution and database task states, with persistent queues and independent workers planned as an upgrade. The current implementation does not automatically recover tasks, so users must restart them after interruptions. Partial recovery in PoC option B does not mean the prototype already has that ability.

### 4.4 Evaluation Conclusions and Limits

The PoCs support the main design choices: independent validation improves itinerary reliability, on-demand information reduces recommendation call costs, and asynchronous execution improves request response. Independent worker recovery provides a direction for future production development.

The evaluation is limited by sample size and metric coverage. Itinerary tests mainly checked known hard conflicts; recommendation tests did not fully assess interest matching and satisfaction; and task tests used simulated times that cannot directly reflect real external service delays and failures. Future work should cover more real travel cases and include end-to-end performance and user experience tests.

## 5. Progress toward the Production System and Further Development Plan

### 5.1 Completed Work and Current Gaps

This stage moved from requirements, design, and interface prototypes to a system prototype demonstrating the core business workflow. It completed technology architecture changes, major module integration, and three comparative PoCs. However, a working course prototype does not mean production requirements for reliability, performance, security, and user experience have been met.

| Area | Current status | Gap to production |
| --- | --- | --- |
| Features | Personalized recommendation, itinerary generation, maps, partial replanning, and detailed guides form a connected workflow. | Broader tests are needed for failure paths, locked and fixed activities, trip lengths, and preferences. |
| Reliability | Independent programmatic checks and limited repair, with task states stored in PostgreSQL. | Restart recovery, retries without duplicate effects, consistency, and backup restoration need more systematic verification. |
| Performance and costs | Asynchronous execution, on-demand search, separate guide requests, and comparative PoC metrics are available. | Real delays and token use across AI, map, and repair stages need analysis; evidence is insufficient to confirm all performance targets. |
| Planning quality | Plans can reflect interests, dates, selected places, and preferences. | Nearby places split across days, limited pace differences, and unnatural rest and transport arrangements still need improvement. |
| Data and operations | Map verification, place matching, and on-demand information are used. | Duplicate POI names, missing opening information, outdated data, and API limits need ongoing management. |
| Deployment and security | Compose containers run the prototype; the modular backend retains an authorization design. | Production settings, permission isolation, credentials, monitoring, alerts, and recovery need verification. Architecture diagrams alone do not prove security acceptance. |

Based on final classroom presentation feedback and later discussion about generation time and natural travel planning, the team identified generation and transport scheduling efficiency, travel experience, and personalization as priorities and proposed the following improvements and plans.

### 5.2 Improving Itinerary Generation and Transport Scheduling Efficiency

Generation time mainly involves initial AI planning, place and transport queries, and later scheduling and repair. Existing runtime samples show that initial AI planning takes a large share of time, alongside repeated route queries. Future work should measure these stages separately, focusing on repeated transport verification requests and recalculation after itinerary changes.

For transport queries, the system can prioritize suitable routes based on chosen transport modes and place distances, instead of repeatedly trying several modes for every neighboring pair. For example, when users select public transport, query transit routes first and try other allowed modes only when no valid result is available. Reuse valid cached results with the same endpoints, transport mode, and departure period. Run independent route requests concurrently within API limits to reduce sequential waiting.

For scheduling and repair, first group places by location and set an initial order to reduce obvious travel back and forth across areas, then query exact transport times and refine the schedule. For local changes, recalculate only the changed activity and neighboring route sections while keeping other valid results. This avoids querying an entire day or itinerary again because of one change. Let the program handle problems solvable by shifting times or adjusting rest gaps. Request AI repair when attractions must be replaced or the itinerary structure changed.

To reduce initial AI planning time, shorten input information and ask the model to return structured places, dates, order, and necessary durations first. Reduce repeated explanations and leave detailed text for guides after confirmation. Compare model settings on the same needs in speed, planning quality, and call costs to select suitable settings.

Evaluation should separately record AI generation time, map request counts and waiting time, scheduling time, and repair costs. Compare total time and itinerary conflicts to ensure faster results do not weaken place verification or transport feasibility checks.

### 5.3 Making Itineraries More Natural and Personalized

Meeting time and transport constraints does not guarantee a plan fits real travel habits. Nearby places on different days, frequent travel across areas, insufficient rest, and unclear differences between paces affect the experience. Future work will improve model planning, program logic, and user feedback.

First, improve the model's understanding of travel needs and planning quality. Refine prompts to explain the visit intensity, durations, and rest needs for each pace, and provide a few human-reviewed examples to show what preferences such as “relaxed” and “packed” mean in practice. Turn common problems, such as nearby attractions on different days, missing rest, and misunderstood interests, into evaluation cases. Compare models and prompt versions with identical inputs, considering needs met, route quality, speed, and costs to choose settings suited to travel planning.

Second, include travel experience more fully in programmatic evaluation and repair. Protect must-visit places, fixed activities, and locked arrangements while grouping nearby attractions suitable for consecutive visits on the same day. Reduce unnecessary backtracking and plan rest based on actual transport, continuous walking, and visit duration. For plans with scattered areas, too little sightseeing, or intensity that does not match the chosen pace, provide warnings and allow targeted quality repair within a limited budget so experience checks can affect final results.

Also, make full use of users' interests and additional needs, and allow specific feedback such as “I want a lunch break,” “stay longer at this attraction,” or “avoid frequent transfers.” Adjust affected activities based on feedback, explain trade-offs when preferences conflict, and offer alternatives while retaining locking, partial replanning, and final confirmation rights.

Future evaluation can combine representative travel cases with tests involving 5–8 target users. Assess needs understanding, interest matching, pace differences, transport burden, and rest, and record satisfaction and manual changes. Comparing models, prompts, and program changes will help confirm whether improvements reduce the work of editing itineraries.

### 5.4 Further Iteration Plan

Further development will first improve prototype stability and generation efficiency, then planning quality, followed by task recovery and production deployment. The stages follow the order below. Durations are estimates from the start of development and may change based on test results and team effort.

| Stage | Estimated duration | Main tasks | Acceptance criteria |
| --- | --- | --- | --- |
| I: Stability and performance | 1–2 weeks | Complete core workflow and failure tests, align validation rules for generation, editing, and saving, measure stage times, and reduce repeated transport queries and recalculation. | On the same needs, generation time or external calls decrease without more hard conflicts; failures retain the original plan. |
| II: Planning quality and user experience | 2 weeks | Compare models and prompts, improve area grouping, pace, rest, and experience repair, and improve progress and error messages. | Complete representative case and target user tests; compare interest matching, transport burden, satisfaction, and manual changes to confirm improvements. |
| III: Task recovery and data maintenance | 2–3 weeks | Introduce a persistent queue and independent workers, improve retries and duplicate submission protection, and improve place matching and outdated information updates. | Tasks recover after service restarts, repeated requests do not cause duplicate writes, and same-name places and outdated information are handled clearly. |
| IV: Production deployment preparation | 1–2 weeks | Improve registration and login entry points, permissions, deployment instructions, monitoring, and backup recovery. | Deploy in a new environment, verify accounts and data isolation, core workflows, and backup recovery, and retain test records. |

## 6. Agentic Development Reflection

### 6.1 Use of AI Coding and Agentic Development

AI supported requirements analysis, design refinement, prototype implementation, and experimental studies, while the team remained responsible for goals, scope, and acceptance criteria. ChatGPT mainly helped analyze requirements, compare technical options, and explain design trade-offs. Codex used repository context to implement features, read logs, locate errors, change code, support testing, and organize design changes.

In the studies, AI tools helped separate experimental variables, compare architectures, and organize test scripts and outputs. Conclusions had to follow actual runtime data rather than model predictions. The team used PoC observations of reliability, speed, and call costs to decide which architectures to retain. In prototyping, Codex helped build pages and APIs, implement itinerary views and map links, and improve interaction and error handling from runtime feedback. The team manually checked whether features behaved as expected, then gave specific problems to Codex for diagnosis and changes.

### 6.2 Main Development Iterations and Lessons

| Development activity | Problems found | Changes and outcomes |
| --- | --- | --- |
| Moving from whitelist planning to autonomous AI proposals followed by verification | Predefined candidates limited coverage and flexibility; information preparation, vector retrieval, and verification formed a complex workflow. | Separate AI content planning from place and transport verification, forming the final autonomous planning, daily scheduling, and limited repair workflow. |
| Integrating validation and saving | Different transport rules during generation and saving sometimes caused generated plans to fail later checks. | Reuse the core route selection and constraint checks to reduce repeated decisions, and check changes with regression tests. Transport buffers and lock handling still differ between entry points and need alignment. |
| Human review of travel experience | Feasible plans could place nearby attractions on different days or fail to reflect the chosen pace. | Make spatial grouping, experience quality, and pace differences future priorities rather than judging quality only by hard conflicts. |
| Controlling AI suggestions and external calls | AI proposed many extensions and refactors, causing repeated changes to core logic; extra searches and generation did not always help. | The team limited change scope and used PoCs to choose search-first recommendation, on-demand web access, limited repair, and separate guide generation, prioritizing changes serving core goals. |

Providing Codex with specific errors, runtime logs, change scope, and acceptance criteria helped narrow problems and make changes more focused. General requests to “optimize everything” could introduce extra refactoring and features, while local changes could overlook other workflows. The team therefore moved toward small changes, runtime checks, and regression testing. Problems such as travel experience still require human review and user feedback; successful code execution alone does not show that they are solved.

### 6.3 Reviewing and Verifying AI-Generated Code and Outputs

The team used the following methods to guide AI-assisted development:

1. Define the problem, goal, scope, and business rules that must stay unchanged before requesting modifications, avoiding unrelated refactoring.
2. Review key changes against requirements and design, focusing on consistency between planning, replanning, validation, and saving.
3. Run the system and inspect pages, task states, planning results, and logs to identify whether problems come from data, external services, model outputs, or program logic.
4. Use regression tests to check for new conflicts and Git to compare changes and keep traceable records.

Clear scope, human review, real execution, and regression testing helped verify AI-generated code and outputs and guide further changes. Team members mainly organized tasks, reviewed results, and controlled change scope during development.

## 7. Open Issues and Risks

| Issue or risk | Possible effect | Mitigation and verification |
| --- | --- | --- |
| POI matching, duplicate names, and missing information | Wrong locations, inaccurate transport calculations, or unreliable opening hours. | Check city, name, coordinates, and place type; reject unsuitable candidates, retain sources and awaiting-verification labels, and avoid silently using unreliable results. |
| Model format and generation stability | Structure errors may cause itinerary or guide failures. | Improve structured output checks, limited retries, and errors; retain valid drafts or confirmed plans and record failures. |
| Generation delay and call costs | Long waits, insufficient quota, or high external costs. | Track stage times and budgets, cache results, limit concurrency, reduce repeated prompts, and use targeted repair; evaluate improvements under real load. |
| Unstable planning quality | Scattered nearby places, unclear pace differences, or repeated manual changes. | Geographic grouping, soft preference improvements, regression tests with representative needs, and real user tests; improve experience rather than only increasing activity counts. |
| External service dependence | Amap, Bailian, or Tavily delays, limits, or outages may cause missing information, failures, or cost changes. | Provider adapters, timeouts, budget limits, on-demand calls, and clear fallback and retry messages. Do not label unverifiable results as reliable. |
| In-process task interruption | Running tasks may stop after backend restarts, requiring new submissions. | Clearly mark interruption and retain plans; later consider persistent queues, independent workers, leases, and protection against duplicate effects. |
| Version and rule consistency | Old task results, local changes, or different checks may affect valid plans. | Use consistent business rules and verify revisions, confirmation transactions, duplicate submissions, and concurrent edits to prevent incorrect overwrites. |
| Production security and operations | Private trip leaks, exposed credentials, or unnoticed failures. | Verify resource ownership, role boundaries, log masking, secret management, backup recovery, monitoring, and alerts. |

## 8. AI Tools Reflection

| Tool | Project contribution | Strengths | Limits and quality assessment |
| --- | --- | --- | --- |
| ChatGPT | Used in Part III for requirements analysis, option comparison, design explanation, improvement ideas, and report structure discussions. | Quickly proposes alternatives and helps explain technical problems and identify omissions. | Suggestions may lack code or runtime evidence and expand scope. Useful for analysis and discussion, but cannot establish that a feature is implemented or verified. |
| Codex | Supported documents, architecture, and diagrams in earlier stages, followed by implementation, log analysis, fixes, and tests in this stage. | Uses repository context to locate modules and support batch changes, tests, and iterations, reducing repetitive work. | Locally correct changes may make other workflows inconsistent; generated code and tests may miss cases. Reliability requires actual execution, code review, and regression results. |
| Doubao | Mainly explained concepts, supported translation, and improved Chinese wording during early requirements work. | Convenient for quick concept and language questions. | Limited in complex architecture, cross-module work, and full project context; technical explanations need checking. |
| Gemini | Added analysis angles, compared wording, and suggested scenarios during early requirements work. | Helps find topics not fully covered in documents. | May suggest features beyond the MVP; suggestions need screening against team size and scope. |

ChatGPT and Codex were the main development tools in this stage. ChatGPT supported requirements discussions, option comparisons, and design ideas. Codex supported implementation, log analysis, fixes, and tests. Bailian models are runtime business components for planning, targeted repair, and detailed guides, with outputs and costs controlled by program checks and budgets.

AI improved option organization, code writing, and diagnosis, but also suggested work beyond scope, introduced local changes affecting other flows, and generated plans that did not fit travel habits. The team therefore needed to screen suggestions using requirements, actual execution, and tests, focusing on consistent business rules and user experience. Future work will continue using clearly scoped tasks and verifiable acceptance criteria to reduce repeated changes and improve AI-assisted development.

## 9. Team Member Contributions

| **Team Member**       | **Main Contributions**                                       |
| --------------------- | ------------------------------------------------------------ |
| Lanqi Niu (2451691)   | Contributed to requirements analysis and refinement of the design, architecture, and business workflows. Primarily responsible for PoC design, experiment script development, experiment execution, and result analysis, providing evidence for architectural decisions and preparing experiment documentation and presentation materials. |
| Jiajia Deng (2452867) | Contributed to requirements analysis and refinement of the design, architecture, and business workflows. Primarily responsible for frontend and backend implementation, database and external service integration, AI-assisted development, code review, testing, and debugging, as well as video recording and demonstration preparation. |
