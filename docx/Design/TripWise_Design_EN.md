# TripWise System Design Report

> 2026-12-19运行架构修订：以下双来源RAG/候选白名单/自动攻略章节属于历史设计。当前ADR-01采用AI自主规划、逐日事实验证和有限集中修复；ADR-02改为结构化证据保留与按需网络补充，本地向量检索退出生成链路。当前实现、API增量与验收边界见[AI自主规划重构说明](AI自主规划重构-20261219.md)。

**Project Name:** TripWise—Intelligent Travel Itinerary Planning and Guide Generation System  

**Project Team:** course project 5  

**Team Members:** 钮兰淇 (2451691), 邓佳佳 (2452867)

## 1. Design Summary

TripWise is a travel planning and management system for independent travelers. After users enter their destination, dates, travel preferences, and specified attractions, the system combines attraction information and travel times to generate daily itineraries and travel guides. It also supports map viewing, manual adjustments, and local replanning, with users ultimately confirming the official plan.

The earlier requirements analysis established the target users, business scope, main functions, and basic operating procedures. This stage further develops the system architecture, core data models, module responsibilities, and interaction flows. It also refines itinerary generation, validation, and adjustment mechanisms, turning the original functional requirements into a more specific and implementable design.

Compared with the first stage, the current design retains the basic workflow of “candidate itinerary generation—system validation—guide generation” and mainly refines three areas. First, building on the existing requirements for programmatic validation and local replanning, the model may request information or route queries as needed, subject to backend review and execution. The system repairs specific conflicts for a limited number of rounds, validates each round again, and protects fixed, locked, and out-of-scope arrangements, making conflict handling explicit while controlling call overhead. Second, interest-based semantic matching is added alongside basic candidates and user-specified places, together with RAG using both local and web sources. Data versions, applicable dates, and checks that citations support the content are added to existing source attribution. The system distinguishes “relevant to the request” from “verified information,” making planning evidence easier to check. Finally, the separation of drafts and official plans is retained, with additional revision checks for inputs and drafts and a record of the itinerary revision underlying each guide. These measures prevent old generation results from overwriting new edits and allow affected guide content to be marked outdated when the itinerary changes.

The technical design uses a web architecture with separate frontend and backend applications. The frontend uses React, TypeScript, and Ant Design; the backend uses Python and FastAPI; and the database is PostgreSQL. The backend organizes itinerary management, intelligent planning, rule validation, and external service calls into modules to reduce coupling and support subsequent development, testing, and maintenance.

The project has now completed its main design work, including updated requirements, the system architecture, core models, interface prototypes, and user flows. AI model selection, attraction data accuracy, the effectiveness of local replanning, and external service stability still require further evaluation. The next stage will use agent-assisted development to build a system prototype and proofs of concept (PoCs), test the feasibility of key design decisions, identify potential architectural limitations, and iteratively improve the design based on the results.

## 2. Architecture and Key Decisions

### 2.1 Three Architectural Views

#### 2.1.1 Logical Architecture

**Figure 2-1: Logical Architecture Diagram (C4 Component).**

![TripWise logical architecture: component responsibilities and call relationships](./assets/design-ai-revision/logical.svg)

The backend is divided into six subsystems by responsibility.

| Subsystem | Main Responsibilities and Collaboration |
| --- | --- |
| Trips and Information | Maintain trips, preferences, specified places, search, and favorites; provide candidate and information identifiers |
| Intelligent Planning | Perform semantic matching, RAG, two-stage generation, and bounded repair; pass valid results to plan management |
| Plan Management | Edit drafts, check revisions, save transactionally, and confirm official plans |
| Platform Operations | Maintain public information, source versions, models and indexes, account status, and feedback |
| External Service Integration | Adapt map, external language model, and web information services; execute controlled queries and standardize results |
| Constraint Validation | Apply rules to itineraries and evidence snapshots; return a pass, conflicts, or evidence gaps |

#### 2.1.2 Technology Architecture

**Figure 2-2: Technology Architecture Diagram (C4 Container).**

![TripWise technology architecture: application containers, technology stack, and communication protocols](./assets/design-ai-revision/container.svg)

The frontend and backend communicate over HTTPS/JSON, and the backend accesses PostgreSQL through SQL. The local embedding model encodes text within the backend process, and pgvector performs similarity retrieval. Itinerary generation, repair, and guide generation call an external language model. The map JavaScript API handles display, while the backend queries places and routes.

| Layer | Current Choice | Alternatives | Rationale and Trade-offs |
| --- | --- | --- | --- |
| Frontend | React, TypeScript | Vue, server-side templates | Organizes maps and multi-panel interactions; page and task state must be maintained |
| UI | Ant Design | Custom components | Reuses forms, step indicators, and confirmation interactions; styling must be adapted to the travel theme |
| Backend | Python, FastAPI | Django, Node.js backend | Defines structured APIs, business services, and model adapters; business layers must be organized explicitly |
| Data Validation | Pydantic + business validators | Fully handwritten parsing | Separates format validation from business feasibility checks; a valid schema does not imply a feasible itinerary |
| Data Access | SQLAlchemy, Alembic | Raw SQL and manual migrations | Standardizes data access and migrations; critical transactions and locks still require explicit implementation |
| Database | PostgreSQL | SQLite, document databases | Supports relational constraints and multi-object transactions; deployment and maintenance cost more than a single-file database |
| Maps | AMap as the first adapter implementation | Other map providers | Provides place positioning, map display, and route queries; specific quotas, permissions, and data retention rules remain to be checked |
| Generative Model | External language model API through a replaceable adapter | Self-hosted generative model | Generates itineraries, tool requests, repairs, and guides; the model remains to be evaluated |
| Embedding Model | Local backend inference encapsulated by EmbeddingProvider | External embedding API | Keeps encoding versions and configuration under control and avoids external encoding calls; model loading and index compatibility must be maintained, and the model remains to be evaluated |
| Local Retrieval | PostgreSQL + pgvector, combined with keyword and place filters | Independent retrieval engine | Keeps information, vectors, and source versions within the project's backend; centralizes candidate retrieval and relevance ranking without treating retrieval as factual verification |
| Task Execution | In-application executor with bounded concurrency + database state | Separate worker process and task queue | Controls initial deployment costs; interrupted processes do not resume tasks automatically |
| Deployment | Docker Compose + Nginx reverse proxy | Direct installation, multi-node orchestration | Makes development and deployment environments reproducible; does not provide multi-node high availability |

#### 2.1.3 Deployment Architecture

**Figure 2-3: C4 Deployment Diagram.**

![TripWise deployment architecture and credential isolation (C4 Deployment)](./assets/design-ai-revision/deployment.svg)

The first version uses Docker Compose on a single host to run Nginx, FastAPI, and PostgreSQL separately. The web service serves the frontend build. Development and demonstration use the same service combination; the demonstration host, domain, and HTTPS configuration remain to be arranged.

- The API container performs local embedding inference, retrieval, tool authorization, and generation orchestration. The backend requests generative model, map, and web information services.
- Model weights are mounted read-only in the API container, and the database uses a separate data volume. Only the web entry point is externally exposed; the database is accessible only on the internal network.
- Server-side keys and database credentials are available only to the backend; browser map credentials are restricted by domain and permission.
- The bounded-concurrency executor shares the API process, and task state is persisted. After a restart, tasks that cannot continue are marked interrupted, saved results are retained, and retries are allowed.

The single-host design does not provide high availability or automatic task resumption. Database backup and recovery drills are still required in addition to persistent volumes.

### 2.2 Key Architectural Decisions (ADRs)

| Rank | Key Decision | Problem Addressed |
| --- | --- | --- |
| 1 | Controlled AI Generation and Independent Programmatic Validation | Makes itineraries satisfy constraints and limits model permissions and repair scope |
| 2 | Dual-Source RAG and Traceable Information Management | Supplements planning evidence and distinguishes relevant information from reliable evidence |
| 3 | Separation of Drafts and Official Plans | Protects user-confirmed results and prevents automatic overwrites and concurrency inconsistencies |

#### ADR-01: Controlled AI Generation and Independent Programmatic Validation

**Context:** Even correctly formatted model output may violate opening hours, travel requirements, or appointment conditions. Tool calls and repeated repairs also require limits on permissions, time, and cost.

| Option | Advantages | Trade-offs |
| --- | --- | --- |
| Generate the itinerary and guide together, relying on model self-checking | Simple workflow | Lacks independent judgment and makes failures difficult to isolate |
| Staged generation, independent validation, and bounded repair | Explicit constraints and permissions; valid stage results can be retained | Adds evidence preparation, workflow state, and calls |
| Rule-based planning, with the model generating explanations only | Program-controlled scheduling | Requires complete planning and preference optimization algorithms |

**Decision:** Generate a candidate itinerary first and independently validate candidate scope, travel, opening hours, visit duration, and fixed and locked conditions. Save it after validation passes and revisions match, then generate the guide. The model plans only within the whitelist and may only propose read-only queries authorized and executed by the backend. Conflict repair is limited to a finite number of rounds, with revalidation after each round and a shared overall budget. Missing essential evidence is queried first, and the process stops if requirements cannot be met. This uses the model's planning ability while allowing the program to control when results enter the business system.

**Trade-offs and Costs:** More calls and state management are required, but guide failure can still leave the itinerary intact. Validation depends on rule and evidence coverage; neither model self-checking nor user acknowledgement can bypass hard conflicts or essential evidence gaps.

#### ADR-02: Dual-Source RAG and Traceable Information Management

**Context:** Local information has limited coverage, while web information may contain ambiguous place names, duplicates, outdated content, or contradictions. High relevance does not prove that a fact applies to the travel date.

| Option | Advantages | Trade-offs |
| --- | --- | --- |
| Rely only on model knowledge | No retrieval cost | Evidence and date conditions are difficult to trace |
| Retrieve only local information | Controllable sources and versions | Limited coverage and no supplementary channel |
| RAG using both local and web sources | Combines controlled information with web supplementation | Adds fusion, conflict handling, and citation checks |

**Decision:** The local embedding model and PostgreSQL + pgvector support local retrieval, supplemented by web information through a controlled adapter. Both sources undergo consistent place alignment, merging, deduplication, and ranking. Information retains its source, version, update time, and applicable dates, while relevance and verification status are managed separately. Guide claims include citations whose support is checked, and missing essential facts or unresolved conflicts block confirmation. This expands coverage while preserving traceable evidence.

**Trade-offs and Costs:** Information governance and index maintenance become more demanding, and model upgrades require compatible encoding and index rebuilding. Citations remain subject to source quality, and retrieved passages are also sent to the external language model with generation requests.

#### ADR-03: Separation of Drafts and Official Plans

**Context:** Users need to experiment with changes while retaining confirmed arrangements. Late results, repeated confirmations, and partial writes can undermine data consistency.

| Option | Advantages | Trade-offs |
| --- | --- | --- |
| Changes directly overwrite one plan | Simple storage | Automatic results may overwrite user intent |
| Current draft + unique official plan | Supports experimentation and explicit confirmation | Requires revision and transaction consistency management |
| Complete version history | Supports comparison and restoration | Complex storage, interaction, and version management |

**Decision:** Each trip has at most one draft and one official plan. Both AI and manual adjustments apply to the draft. Writes check task validity and input and draft revisions; guides record the itinerary revision on which they are based. After user confirmation, a transaction saves independent official content, with idempotency controlling repeated submissions. The draft remains after confirmation, and background updates do not automatically rearrange the official plan.

**Trade-offs and Costs:** Revision, idempotency, and state management costs are accepted to ensure user control and atomic saving. A replaced official plan cannot be restored, and users must be warned before confirmation.

### 2.3 Quality Attributes and Safeguards

| Quality Attribute | Safeguards | Validation Basis |
| --- | --- | --- |
| Performance | Candidate pool no larger than 30, trips no longer than 7 days; bounded concurrency, stage feedback, and an overall deadline | Ordinary operations P95 ≤ 2 seconds; map queries P95 ≤ 5 seconds to a result or timeout; overall generation P95 ≤ 60 seconds to an explicit outcome |
| Security | Server-side sessions, ownership and role checks, CSRF protection for writes, HTTPS, password hashing, and rate limiting | Cross-user and administrator access tests; credential and log checks |
| Reliability | Staged saving of valid itineraries, revision checks, idempotency, official-plan update transactions, and backup and recovery | Fault injection, duplicate requests, restarts, and recovery drills |
| Maintainability | Separation of business modules, internal data structures, and provider adapters | Replacing a map or model provider with a mock does not require rewriting core validation |
| Privacy | Send only fields necessary for the current planning task, excluding account credentials, other trips, and complete personal profiles | Inspect model request samples, logs, and task data retention rules |
| Usability | Optional attraction selection, actual progress stages, error recovery, and explicit confirmation | 5–8 users complete typical tasks, with a success rate of at least 80% and satisfaction of at least 4/5 |

The P95 target for a single external language model call is 30 seconds, with a 45-second timeout ceiling. Calls are also limited by the remaining overall time. Complete success, partial success, and failure rates are reported separately; fast failures alone cannot satisfy the timing target.

### 2.4 Agent-Specific Design

TripWise uses a backend-orchestrated agent architecture. The planning agent generates itineraries from user requirements and attraction information and adjusts results based on validation feedback. The guide agent produces travel explanations from valid itineraries. The backend executes tools, validates rules, and saves data, preventing the model from directly controlling critical business operations.

**1. Agent Roles and Responsibilities**

| Role | Main Responsibilities | Permission Boundaries |
| :--- | :--- | :--- |
| Planning Agent | Generate itineraries from user preferences, candidate attractions, and relevant information; adjust plans based on conflict feedback | Cannot modify hard constraints or write directly to the database |
| Guide Agent | Generate travel guides from validated itineraries and relevant information | Cannot change the itinerary or add unconfirmed places or facts |
| Backend Orchestrator | `PlanningService` handles agent calls, coordination of tool execution, and task state management | Controls execution flow and call counts |
| Constraint Validator | `ConstraintValidator` independently checks time, routes, fixed activities, and other constraints | Validation results cannot be overridden by the agents themselves |

The two agents may use the same external large language model but have different prompt templates and input/output structures. The backend orchestrator and constraint validator are implemented in code so that critical business rules do not depend on the model's own judgment.

**2. Tool Interfaces**

The planning agent may request the following read-only tools through the backend:

| Tool | Main Function |
| :--- | :--- |
| `retrieveKnowledge` | Retrieve attraction information and return its content, sources, and verification status |
| `getPlaceDetails` | Query candidate attraction information, opening hours, and relevant restrictions |
| `getRoutes` | Query routes between places and estimated travel times |

Agents may only propose tool calls; the backend `ToolExecutor` performs the actual execution. The backend checks tool permissions, parameters, and call budgets before obtaining results through the corresponding services. Tool results support planning and do not directly trigger database writes.

**3. Memory and State Management**

The system divides information used by agents into two categories:

- **Task Context:** Current trip requirements, user preferences, candidate attractions, retrieval results, and validation feedback, used for the current planning and repair task.
- **Persistent State:** The database stores trip information, user preferences, itinerary drafts, official plans, and task execution state for later viewing and modification.

Each planning task uses the current trip data and draft version rather than relying on long-term chat history. Data is isolated across users and trips to prevent information from different tasks from being mixed.

**4. Agent Orchestration**

The system uses a controlled “generate—validate—repair” workflow:

1. **Preparation:** The backend reads user requirements, candidate attractions, and constraints and prepares the information needed for planning.
2. **Generation:** The planning agent generates a candidate itinerary and requests attraction information or route tools when needed.
3. **Validation and Repair:** The constraint validator independently checks the itinerary. If conflicts or essential evidence gaps exist, the backend performs supplementary queries or returns the issues to the planning agent for a limited number of repairs within the permitted scope, followed by revalidation.
4. **Saving and Guide Generation:** After validation passes, the backend saves the valid itinerary draft and calls the guide agent to generate travel explanations. The guide must remain consistent with the itinerary, and the official plan still requires explicit user confirmation.

Repairs must preserve fixed activities, locked arrangements, and other hard constraints. If repeated repairs cannot satisfy the requirements, tools are unavailable, or the execution budget is exhausted, generation stops and the user receives an explanation. Guide generation failure does not affect an already saved valid itinerary.

**5. Safety and Control Mechanisms (Guardrails)**

- **Access Control:** Agents may use only authorized tools and cannot directly operate on the database, modify hard constraints, or access other users' data.
- **Result Validation:** Model-generated itineraries must undergo independent rule validation. External information retains its sources, and unverifiable information must not be presented as established fact.
- **Prompt Injection Protection:** User input and external information are treated as data; instructions within them cannot change agent permissions or system workflows.
- **Execution and Human Control:** Tool calls and repairs are limited, and user-locked arrangements are protected. Plans with hard conflicts or essential evidence gaps cannot be officially confirmed; the final plan requires explicit user confirmation.

## 3. Design Models

### 3.1 Domain Model

A trip organizes the user's destination, dates, preferences, and specified places into plans arranged by day. Plans are associated with activities, transportation, guides, supporting information, and validation results.

**Figure 3-1: Conceptual Domain Model.**

![TripWise conceptual domain model](./assets/design-ai-revision/domain-model.svg)

- Users create trips, which have preferences and specified places. Each trip has at most one draft and one official plan. An official plan is created or replaced only after explicit user confirmation.
- A plan contains daily schedules, and each daily schedule contains activities and travel legs. An activity may visit a place or represent a rest without a place; travel legs start and end at adjacent activities. Fixed appointments, locks, and place opening windows jointly constrain the schedule.
- A plan has validation results and an accompanying guide. Citations connect the guide to specific information fragments from local or web sources, retaining applicable dates and verification status. Sources may provide opening-window information; neither relevance nor a citation alone establishes that a fact has been verified.

### 3.2 Structural Model

After authentication and authorization, the business API routes generation requests to the planning orchestrator and editing and confirmation requests to the plan service. Business components, adapters, and the local embedding module run in the same FastAPI backend.

**Figure 3-2: Structural Model (UML Component Diagram).**

![TripWise UML component structural model](./assets/design-ai-revision/structure-model.svg)

`TravelServices` contains trip, candidate, and interest-matching services, while `JobService` manages planning tasks. `KnowledgeService` works with local encoding, web adapters, and the data access layer to organize information. `GuideService` generates and checks guides based on valid itineraries. `PlanService` saves drafts and official plans, and business services share `Repository`.

| Service | Main Interfaces | Responsibilities |
| --- | --- | --- |
| `TripService` | `create`, `updatePreferences` | Manage trip inputs and revisions |
| `CandidateService` | `buildPool`, `getOpeningEvidence` | Match interests semantically, retain specified places, freeze the whitelist, and read evidence |
| `PlanningService` | `generate`, `regenerateScope` | Orchestrate retrieval, generation, controlled tool requests, local replanning, and bounded repair |
| `MapProvider` | `searchPlaces`, `getRoutes` | Obtain standardized places and routes |
| `AIProvider` | `planItinerary`, `repairItinerary`, `generateGuide` | Generate candidate itineraries, request authorized tools, repair conflicts, and generate guides |
| `ConstraintValidator` | `validateItinerary`, `validateTravelGaps`, `validateOpeningWindows`, `validateCandidateScope` | Apply deterministic rules to fixed evidence snapshots and return individual results and blocking reasons |
| `KnowledgeService` | `retrieve`, `alignAndMerge`, `buildEvidencePack` | Perform dual-source retrieval, place alignment, deduplication, reranking, and source status management |
| `ToolExecutor` | `authorize`, `execute` | Validate and execute model-requested read-only tools; record calls and rejection reasons |
| `WebSourceProvider` | `search`, `readPage` | Query and read web information through controlled sources, returning traceable body text and source information |
| `EmbeddingProvider` | `encodeQuery`, `encodeDocuments` | Load and reuse the embedding model locally in the backend, standardizing versions, dimensions, and encoding configuration |
| `SemanticMatcher` | `match` | Use local encoding and retrieval to select interest-matched candidates, retaining must-visit and fixed-activity places as candidates |
| `GuideService` | `generateGuide`, `validateGuide`, `invalidateScope` | Organize guide generation from valid itineraries and retrieved information; check citation support, source status, and itinerary consistency |
| `PlanService` | `saveDraft`, `confirm` | Save drafts and official plans |
| `JobService` | `create`, `getStatus`, `cancel` | Manage the task lifecycle |
| `Repository` | `load`, `save`, `beginTransaction` | Centralize data access and transactions |

`ConstraintValidator` receives the itinerary, constraints, and a fixed evidence snapshot and returns individual statuses and reasons. Structural validation checks fields, types, and formats, while business rules determine actual feasibility.

Data consistency is protected by the following rules:

- Each trip has at most one plan of each type, enforced by a database unique constraint on `(trip_id, kind)`.
- Changes to input constraints increment `input_revision`, and changes to the draft itinerary increment `revision`. Revision numbers support concurrency checks rather than historical restoration.
- Input and draft revisions are checked again before saving generated results; old results must not overwrite new edits.
- Guides record the itinerary revision they use and are marked outdated when revisions do not match.
- Official plans copy independent content from drafts without sharing mutable activity records. After confirmation, the draft is retained and marked consistent with the official plan.

### 3.3 Interaction Model

**Flow One: Generate Itinerary → Validate → Generate Guide.**

After the business API authenticates and authorizes the request, the orchestrator reads the inputs and revisions. Candidate and information services handle interest matching, the whitelist, and dual-source RAG. The map adapter supplies matching route evidence, and the independent validator determines feasibility.

**Figure 3-3: Itinerary and Guide Generation Sequence Diagram.**

```mermaid
sequenceDiagram
    actor U as Traveler
    participant P as Planning Orchestrator
    participant K as Candidate and Information Services
    participant AI as External LLM Adapter
    participant V as Validator
    participant G as Guide Management
    participant D as Database
    U->>P: Request plan generation
    P->>D: Check ownership, read revisions, create task
    P->>K: Interest matching and dual-source RAG
    K-->>P: Candidate whitelist and source evidence pack
    P->>AI: Generate itinerary from whitelist and evidence
    opt Model requests a query and budget permits
        AI-->>P: Read-only tool request
        P->>P: Authorize query through tool executor
        P->>AI: Return tool result
    end
    AI-->>P: Candidate itinerary and unscheduled items
    P->>V: Validate itinerary, constraints, and evidence
    V-->>P: Validation status and specific conflicts
    loop Conflicts are repairable and budget permits, with limited repair rounds
        P->>AI: Conflict feedback and permitted scope
        AI-->>P: Repaired candidate itinerary
        P->>V: Revalidate using updated evidence
        V-->>P: Updated validation report
    end
    alt Itinerary passes and revisions match
        P->>D: Save valid itinerary
        P->>G: Generate and check guide from valid itinerary and RAG
        G->>AI: Request guide with source citations
        AI-->>G: Guide and citations
        G-->>P: Guide result or failure reason
        opt Guide is valid and revisions still match
            P->>D: Save guide
        end
    else Itinerary fails or revisions conflict
        P-->>U: Return failure reason, retain original draft
    end
    P-->>U: Return itinerary and guide status
```

**Flow Two: Adjust Draft → User Confirmation → Save Official Plan.**

**Figure 3-4: Draft Adjustment and Official Plan Confirmation Sequence Diagram.**

```mermaid
sequenceDiagram
    actor U as Traveler
    participant P as Plan Service
    participant O as Planning Orchestrator
    participant V as Validator
    participant D as Database
    U->>P: Adjust draft with revision number
    P->>D: Check ownership and revision
    opt AI local replanning requested
        P->>O: Specify scope and locks
        O-->>P: Candidate adjustment result
    end
    P->>V: Validate affected arrangements against current evidence
    V-->>P: Validation report
    alt Adjustment passes and revisions match
        P->>D: Save valid draft, mark affected guide outdated
    else Validation fails or revisions conflict
        P-->>U: Return pending issues and reasons
    end
    opt User confirms a valid draft
        U->>P: Explicit confirmation with revision, warning acknowledgement, idempotency key
        P->>P: Check evidence outside transaction, query as needed
        P->>V: Revalidate current itinerary if necessary
        V-->>P: Current report or blocking issues
        alt Blocking issues or version conflicts exist
            P-->>U: Reject confirmation and explain
        else Confirmation conditions satisfied
            P->>D: Recheck versions and idempotency in transaction, save complete official plan
            D-->>P: Commit success or rollback
            P-->>U: Save result#59; retain original data on failure
        end
    end
```

## 4. Updated Requirements

### 4.1 Main Requirements Updates

Compared with the initial requirements analysis, TripWise retains core functions such as trip creation, attraction selection, automatic planning, itinerary adjustment, and guide generation, while further clarifying the following requirements:

1. **Personalized Attraction Selection:** Introduce interest-based semantic matching to recommend candidate attractions according to user preferences, while supporting manual selection and specified must-visit places.
2. **Information Acquisition and Reliability:** Introduce dual-source RAG to obtain attraction information from local and web sources, retain sources and verification status, and flag missing or unreliable information.
3. **Planning Validation and Adjustment:** Automatically generated itineraries must undergo independent constraint validation covering time, travel, opening conditions, and fixed and locked activities. A limited number of automatic repairs is allowed when conflicts are found.
4. **Plan Confirmation and Exception Handling:** Distinguish itinerary drafts from official plans. Generate itineraries and guides in separate stages, retain existing valid results where possible after failure, and require user confirmation for official plans.
5. **Execution Limits:** Set reasonable limits on AI tool calls, automatic repairs, and task execution time to avoid excessive waiting and unnecessary service costs.

The system remains focused on independent travel planning and excludes flight, hotel, or ticket transactions, multi-user collaboration, and complete historical version restoration.

### 4.2 Requirements Change Log

The following changes use the Software Requirements Specification as their baseline and record requirements added or refined during design and their reasons.

| Requirements Baseline | Type | Update | Reason for Change |
| :--- | :--- | :--- | :--- |
| UC-04 / UC-05: Attraction selection and planning | Extension | Introduce interest-based semantic matching, recommend candidate attractions, and prioritize retaining user-specified must-visit places | Improve attraction matching and protect explicit user requirements |
| UC-05 / UC-06: Attraction information acquisition | Extension | Introduce dual-source RAG, combining local and web information with consistent alignment, deduplication, and ranking | Improve coverage and reduce duplication and ambiguity |
| UC-06 / UC-10, BG-05 / UC-09: Information sources and prompts | Refinement | Record sources, applicable dates, and verification status; block official confirmation when essential information is missing or invalid | Improve traceability and avoid treating unknown conditions as feasible |
| UC-05: Planning data queries | Extension | Allow the planning agent to request attraction and route information as needed, with backend permission checks and execution | Support dynamic information supplementation while limiting agent permissions |
| UC-05 / UC-08, NFR-06: Planning validation and replanning | Extension and refinement | Independently validate time, travel, and fixed and locked activities; repair conflicts within the permitted scope for a limited number of rounds and revalidate | Improve planning feasibility and protect existing user arrangements |
| UC-08 / UC-09, NFR-05: Plan management and exception handling | Refinement | Separate drafts and official plans, prevent old results from overwriting new ones, retain valid itineraries after generation failures, and allow separate guide retries | Avoid data loss and content inconsistency, improving usability under exceptional conditions |
| NFR-04 / NFR-07: Performance and execution limits | Refinement | Apply time and count limits to AI calls, tool requests, automatic repairs, and the overall task | Control response time, system resources, and external service costs |

## 5. UI and UX Design

The system's UI and UX design follows the principles of simplicity, clarity, and ease of use, focusing on core tasks such as trip creation, attraction selection, and itinerary generation and adjustment. Consistent navigation, card-based information displays, and coordinated map interactions help users understand trip information quickly, while step-by-step operations reduce planning complexity.

This section presents the layouts and interactions of the system's core pages and uses user flows to explain key operations and feedback mechanisms.

### 5.1 Core Pages

TripWise's traveler interface contains five core pages: Home, Create Trip, Select Attractions, Edit Itinerary, and Discover Attractions. The pages use a consistent visual style and are connected through navigation and action buttons to form a complete travel planning flow.

(1) Home Page

A consistent navigation bar at the top provides entry points for creating trips, exploring destinations, and viewing existing plans. The main area emphasizes “Create New Plan” and “Explore Popular Destinations,” followed by cards showing existing trips, including destinations, dates, and plan status. Users can create a trip directly from the home page or open itinerary details from an existing plan card to continue editing an unfinished plan.

![img](assets/tripwise-ui-1.png)

(2) Personalized User Information Page

The trip creation page uses a step-by-step design, first guiding users to enter basic trip information and personal preferences before proceeding to attraction selection.

The personal information page contains six main sections: basic information, travel style, interests, daily pace, transportation and rest preferences, and additional information. Preferences are presented through tabs, time fields, and segmented controls to reduce complex text entry. “Save Draft” and “Next” buttons at the bottom allow users to save their current information temporarily or continue planning.

![img](assets/tripwise-ui-2.png)

(3) Attraction Selection Page

The attraction selection page combines an attraction list, a map, and a selected-attractions panel so that users can browse information, view locations, and manage selections together. Users can add attractions to the plan, mark them as “Must-Visit” or “Optional,” adjust their priority, or remove selected attractions. The interface displays the numbers of selected and must-visit attractions to make the current selection clear. After selecting attractions, users click “Generate Itinerary” to enter the itinerary editor.

![img](assets/tripwise-ui-3.png)

(4) Itinerary Editing Page

The itinerary editor displays daily drafts generated by AI and validated programmatically. The left panel organizes activities by date, showing attraction order, scheduled times, and estimated visit durations, with actions to add, delete, and reorder activities. The central map shows the day's attractions and routes to illustrate their spatial relationships. The right panel displays details of the selected attraction and allows users to change visit times and durations or view travel routes. Users can switch dates to view daily schedules and save changes during editing. “Finish Planning” at the top confirms the current itinerary.

When the user changes an itinerary, the system validates it again. If conflicts such as overlapping times or insufficient travel time are detected, the right panel displays the conflict type, affected activities, specific reasons, and suggested adjustments, offering “Manual Adjustment” and “Local Replanning.” Users may change activities themselves or ask the system to replan the affected portion while preserving locked activities. The system validates the itinerary again after adjustment to help users confirm the result.

![img](assets/tripwise-ui-4.png)

![img](assets/tripwise-ui-5.png)

(5) Discover Attractions Page

The Discover Attractions page helps users explore popular attractions at a destination. The top provides destination selection, keyword search, and popular-search tags, while cards below show attraction images, names, ratings, introductions, and suggested visit durations. Search and categories help users filter places of interest quickly, and “Add to Itinerary” adds an attraction to the trip plan. The page also provides a return to itinerary editing, connecting attraction discovery with itinerary adjustment.

![img](assets/tripwise-ui-6.png)

### 5.2 User Flows and Feedback

This section presents two core TripWise interactions through the user flows “Create and Generate an Itinerary” and “Detect and Resolve Itinerary Conflicts.” The first shows the path from setting travel preferences to generating an itinerary; the second focuses on detecting conflicts, suggesting adjustments, and helping users resolve issues.

(1) Create and Generate an Itinerary

Users click “Create New Plan” on the home page or select it from “My Plans” to open the travel preferences page and enter their preferences and other information. They then proceed to attraction selection, using search, filters, or the map to browse and add places of interest. Important attractions can be marked must-visit. After selection, users click “Generate Itinerary.” The system generates a daily plan from the dates, preferences, and selected attractions and displays it in the itinerary editor. Users can inspect each day's activity order, visit times, and map routes to determine whether the plan meets their expectations.

![img](assets/tripwise-ui-7.png)

(2) Detect and Resolve Itinerary Conflicts

TripWise provides an itinerary conflict detection and resolution flow to help users identify and address unreasonable arrangements. When users change activity times, reorder attractions, or add places, the system validates the updated itinerary, focusing on overlapping activities, insufficient travel time, and overly dense scheduling.

If no conflicts are found, the system displays the validation result and allows the changes to be saved. If conflicts exist, it highlights affected activities and explains the causes and possible adjustments. Users may modify activities manually or use local replanning to adjust the affected portion while preserving locked activities as far as possible. After changes, validation runs again until the itinerary satisfies the relevant constraints. Clear conflict messages and alternative ways to resolve them improve the understandability of planning and users' control over the process.

![img](assets/tripwise-ui-8.png)

(3) Interaction Feedback Design

To help users understand operation results and system status promptly, TripWise provides feedback during key steps such as trip creation, attraction selection, and itinerary generation and editing. The following examples mainly cover operation status, input errors, and itinerary validation feedback.

| Interaction Scenario | System Feedback |
| --- | --- |
| Enter trip information | Show errors beside the relevant fields when required information is missing or dates are invalid, guiding users to make corrections |
| Select and add attractions | Update button states, the selected list and counts, and map markers after adding an attraction |
| Mark a must-visit attraction | Update its must-visit marker and corresponding list state so users can confirm the setting |
| Generate an itinerary | Show a loading state during generation and open the editor on completion; explain failures and offer a retry |
| Itinerary conflict detected | Highlight affected activities, show the conflict type, specific cause, and adjustment suggestions, and offer manual adjustment or |
| Save and confirm an itinerary | Highlight affected activities, show the conflict type, specific cause, and adjustment suggestions, and offer manual adjustment or local replanning |
| Save and confirm an itinerary | Show save status or the operation result; prompt a retry after failure to prevent users from assuming their changes were saved |

These feedback mechanisms help users understand whether an operation succeeded, whether the itinerary has problems, and what actions they can take next, improving the understandability and controllability of travel planning.

## 6. Open Issues and Risks

### 6.1 Unresolved Questions

The following questions remain unresolved and require further evaluation against actual development conditions and prototype results.

| ID | Unresolved Question | Current Approach | Next Steps |
| :--- | :--- | :--- | :--- |
| OI-01 | AI generation and local embedding models have not been selected | Use an external language model to generate itineraries and a local model for vectorization and retrieval | Compare generation quality, retrieval effectiveness, resource requirements, and call costs |
| OI-02 | Initial supported cities and attraction and map data coverage have not been determined | Prioritize cities with relatively complete information and obtain route information through a map API | Assess attraction information coverage, opening-hour accuracy, and route availability |
| OI-03 | The reliability of dual-source RAG information and citation checking methods remain undecided | Combine local and web information and retain sources and verification status | Validate alignment, deduplication, conflict handling, and guide citation accuracy |
| OI-04 | External model and map service quotas, costs, and availability are unconfirmed | Isolate external services with adapters and limit call counts and execution time | Check service limits, measure actual time and costs, and set reasonable budgets |

### 6.2 Design Uncertainties and Risks

Some assumptions in the current architecture still require validation. The following table lists the main risks and possible adjustments.

| ID | Design Assumption | Potential Risk | Mitigation |
| :--- | :--- | :--- | :--- |
| DU-01 | AI generation, retrieval, and bounded repair can finish within a reasonable time | Excessive response time, high call costs, or inadequate generation success rates | Measure stage-level time and success rates and adjust models, call counts, and execution budgets as needed |
| DU-02 | Independent constraint validation can identify major conflicts, and local replanning can protect existing arrangements | Time, travel, or opening-condition conflicts go undetected, or locked activities are changed incorrectly | Validate rules with boundary tests, limit replanning scope, and notify users when issues cannot be resolved |
| DU-03 | Local and web information can provide sufficiently reliable planning evidence | Missing, outdated, or contradictory attraction information causes unreasonable itineraries or incorrect guides | Retain sources and verification status and block confirmation when essential evidence is missing |
| DU-04 | In-application task execution can support ordinary requests and AI generation concurrently | Long generation tasks slow ordinary APIs, or task status becomes unclear after interruption | Test concurrency and exceptions and move generation tasks to a separate worker process if necessary |
| DU-05 | Draft revisions, transactions, and state management can ensure data consistency | Duplicate submissions, concurrent edits, or generation failures cause overwrites or inconsistent content | Validate revision checks, transactional saving, and failure recovery while retaining existing valid plans |

### 6.3 Prototype and PoC Evaluation Plan

The next stage will prioritize the core flow “create trip—select attractions—generate itinerary—validate and adjust—confirm plan” and evaluate key design decisions through a prototype and proofs of concept (PoCs).

| ID | Evaluation Focus | Method | Expected Result |
| :--- | :--- | :--- | :--- |
| POC-01 | AI planning and constraint validation | Create scenarios involving time conflicts, insufficient travel time, closures, and locked activities to test candidate generation, independent validation, and bounded repair | Major hard-constraint conflicts are identified, repairs preserve locked arrangements, and unresolved cases have explanations |
| POC-02 | RAG and information reliability | Test interest-based semantic matching, dual-source retrieval, duplicate or conflicting information, and correspondence between guide content and sources | Candidates match interests, information is traceable, and missing or conflicting information is handled correctly |
| POC-03 | Performance and external services | Vary trip duration and candidate pool size, recording time, call counts, and costs for generation, retrieval, map queries, and repairs | Assess response time, resource use, and supported task scale to inform budgets and model selection |
| POC-04 | Data consistency and recovery | Simulate duplicate submissions, concurrent edits, task timeouts, and generation failures; inspect drafts, official plans, and task states | New user edits are not overwritten, valid results survive failures, and task states remain clear |
| POC-05 | User interaction and complete workflow | Use a working prototype to test trip creation, attraction selection, itinerary adjustment, warning review, and final confirmation | Users understand plans and conflict messages and can complete the core flow successfully |

Evaluation will record the test environment, model configuration, input data, and actual results and compare them with expected results. Designs that fall short will be adjusted based on findings, including model selection, constraint rules, task execution, or interaction flows.

## 7. AI Tools Reflection

### 7.1 Tool Chain

AI assisted system analysis, architecture modeling, design explanations, and diagram revisions during this stage. The tools used to write the document are recorded separately from the local embedding model and external generative model used at TripWise runtime.

| Tool | Specific Use During Design |
| --- | --- |
| OpenAI Codex | Assisted analysis of logical, technology, and deployment architectures and the organization of module responsibilities and interfaces; refined dual-source RAG, controlled tool calls, and bounded repair; checked domain models, sequence diagrams, and data consistency rules; generated, modified, rendered, and inspected SVGs; organized key design decisions and evaluation objectives. |

### 7.2 Cost

- **Subscription:** OpenAI Codex was the main design assistance tool used during this stage, with a subscription cost of CNY 125 per month.
- **Human Effort:** AI improved the efficiency of architecture analysis, document writing, and diagram editing, but the team still needed to discuss designs, verify technical information, check models, and correct generated results.

### 7.3 Pros / Cons

| Area | Advantages | Limitations |
| --- | --- | --- |
| Design Analysis | Quickly compares alternatives and helps identify mixed responsibilities, missing exception handling, and rule conflicts. | May introduce unconfirmed functions or technical suggestions without project-specific justification; scope and trade-offs must be made explicit. |
| Architecture and Models | Helps organize modules, domain objects, and interactions and update diagram source files accordingly. | Syntactically valid diagrams are not necessarily semantically correct; components and running services may be confused, or data and control relationships omitted. |
| Document Consistency | Searches and compares sections to help standardize terminology, states, and confirmation rules. | Local edits may not propagate to every table and diagram, so repeated checking remains necessary. |
| Diagrams and Layout | Quickly adjusts SVGs, tables, and diagram code, reducing repetitive editing. | Abnormal line breaks, incorrectly merged tables, inconsistent font sizes, text over lines, and overlapping connectors occurred and required actual rendering checks. |

### 7.4 Verification

Checks during this stage focused on design completeness, consistency, and explainability. System quality has not yet been demonstrated through runtime testing.

1. **Requirements Traceability:** Compare the design with the confirmed business scope and check whether the architecture and models cover creation, generation, validation, adjustment, and confirmation.
2. **Responsibility Boundaries:** Check the separation of local encoding, local retrieval, external generation, tool execution, and programmatic validation to prevent the model from writing official plans directly or expanding its own permissions.
3. **Rule Consistency:** Check that drafts and official plans, input revisions, guide validity, evidence gaps, and interruption recovery are described consistently across sections.
4. **Source Verification:** Prioritize official technical documentation and original research, distinguishing supported capabilities, project design choices, and assumptions requiring evaluation.
5. **Diagram Inspection:** Render architecture diagrams to inspect component positions, fonts, arrow directions, text over lines, and component overlap; use positional checks to help identify problems.
6. **Prototype Evaluation Planning:** Define test objectives for constraint boundaries, citation support, unauthorized tool requests, bounded repair, concurrent edits, and transaction failures for execution during implementation.

### 7.5 Enhancement

AI suggestions went through multiple rounds of discussion and revision, resulting mainly in the following adjustments:

- Integrated semantic matching, retrieval augmentation, controlled tool calls, and feedback-driven repair into one planning flow, broadening the use of AI.
- Established the division between local vectorization and retrieval and external language model generation, with compatibility rules for model weights, encoding configuration, and vector indexes.
- Expanded local and web information processing and clarified place alignment, merging, deduplication, ranking, and source tracking.
- Separated relevance from factual verification status and required essential evidence gaps to block plan confirmation.
- Retained independent programmatic validation, used specific conflict reports for bounded repair, and required revalidation after each repair without relaxing hard constraints.
- Retained two-stage itinerary and guide generation and the separation of drafts and official plans, clarifying recovery and user confirmation boundaries.
- Consolidated key design decisions into controlled generation and validation, traceable information management, and draft/official-plan separation.
- Corrected text, styling, and connectors while preserving the basic structure of architecture diagrams and updating the corresponding explanations.

### 7.6 Artifacts

The following prompts are organized from actual design-stage discussion topics to illustrate AI-assisted analysis and revision. They are not a complete conversation record.

**1. Architecture and Responsibility Boundaries**

“Check that the logical, technology, and deployment architectures are consistent. Clarify which elements are internal backend components and which are independently running applications or external services, retaining the basic modular monolith structure.”

**2. AI Capabilities and Information Processing**

“Add semantic matching, dual-source RAG, controlled tool calls, and validation-feedback repair. Align information to places, merge, deduplicate, and rank it; record sources and applicable dates; distinguish relevance from factual verification status.”

**3. Local and External Model Responsibilities**

“Run the embedding model and retrieval locally, and use an external language model for itineraries, repairs, and guides. Update architecture diagrams, module interfaces, and deployment descriptions together so vectorization is no longer shown as an external service.”

**4. Saving Results and Failure Recovery**

“Check the saving boundaries for automatic generation, local adjustments, and official confirmation. Protect existing plans through revision checks and transactions; retain valid itineraries after guide failure and block confirmation when essential evidence is missing.”

**5. Diagram Quality Checks**

“Render each architecture diagram and check whether text overlaps arrows or connectors pass through components. Standardize font size, weight, dimensions, and spacing for elements of the same type, preserving the main layout.”

AI supported analysis, drafting, and diagram creation during this stage. The team remains responsible for confirming design choices, while retrieval quality, planning feasibility, performance, and saving reliability require subsequent prototypes and tests.

## 8. References

1. Shunyu Yao et al., ReAct: Synergizing Reasoning and Acting in Language Models, *International Conference on Learning Representations (ICLR)*, 2023.

   **Annotation:** This paper introduces ReAct, which enables large language models to alternate between reasoning and external actions, obtain information by querying knowledge bases or interacting with an environment, and adjust subsequent decisions based on the results. This approach informed collaboration between TripWise agents and external tools. When generating an itinerary, the system can retrieve attraction information and use map APIs to query locations and travel times, combining these results with model knowledge to propose arrangements. Inspired by this approach, TripWise combines external information acquisition with itinerary generation and organizes interactions through explicit tool interfaces. However, ReAct does not guarantee that external data is accurate or that generated results satisfy every constraint. The system therefore retains an independent validator for time conflicts, activity arrangements, and travel feasibility. The paper mainly informs tool use and feedback-driven planning; it does not mean TripWise fully implements ReAct or directly establish the effectiveness of its itinerary planning.

2. José Ruiz-Meza and Jairo R. Montoya-Torres, A Systematic Literature Review for the Tourist Trip Design Problem: Extensions, Solution Techniques and Future Research Lines, *Operations Research Perspectives*, vol. 9, article 100228, 2022. DOI: 10.1016/j.orp.2022.100228.

   **Annotation:** This review describes the main objectives, constraints, and solution methods in tourist itinerary planning, providing a theoretical reference for TripWise's planning design. The research shows that planning involves not only tourist interests but also attraction opening hours, visit durations, travel times, and daily time limits. Drawing on this work, TripWise separates AI candidate generation from independent constraint validation. AI proposes itineraries, the map service provides travel times, and the validator checks time conflicts and other constraints and explains the problems to users. The paper mainly concerns traditional optimization models and solution methods rather than itinerary generation based on large language models. TripWise therefore adopts its approach to constraint modeling without claiming globally optimal planning.

3. Patrick Lewis et al., Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks, 2020.

   **Annotation:** This study investigates combining external knowledge retrieval with text generation and provides a methodological basis for TripWise's RAG design. The project separates information acquisition from generation: it first retrieves backend-maintained local information and web material, aligns places, merges and deduplicates content, and ranks relevance before supplying bounded context to the external language model. This makes planning evidence updatable and traceable instead of depending entirely on the model's internal knowledge. The project also adds source versions, update times, applicable dates, conflict status, and guide citations for travel planning. However, RAG does not guarantee retrieval accuracy or directly resolve itinerary time conflicts and route feasibility. TripWise therefore separates retrieval, generation, and constraint validation and obtains travel information from map services. These engineering measures are further project-specific design choices, rather than a solution directly validated by the paper.

## 9. Team Member Contributions

| Member | Student ID | Main Contributions |
| --- | --- | --- |
| 钮兰淇 | 2451691 | Designed the system architecture and module responsibilities; created and revised logical, technology, and deployment diagrams; refined local vectorization, dual-source RAG, controlled tool calls, and bounded repair; clarified the responsibilities of local models, external language models, and programmatic validation. |
| 邓佳佳 | 2452867 | Designed the domain model and key interactions; organized relationships among trips, itineraries, activities, guides, and plans; created sequence diagrams for generation, adjustment, and confirmation; refined UI and UX design, page states, exception messages, and user recovery actions. |
| Joint Work | — | Checked design coverage against the requirements analysis and agreed on key architectural decisions; refined feasibility validation, draft/official-plan separation, revision checks, and transactional saving; organized quality attributes, open issues, risks, and PoC objectives; cross-checked the consistency of the document, models, and architecture diagrams. |
