# TripWise Software Requirements Specification

**Project Team:** course project 5

**Members:** 钮兰淇 (2451691), 邓佳佳 (2452867)  

[TOC]

## 1. Introduction

### 1.1 Purpose

This document describes the overall requirements for the first version of TripWise. It defines the project background, product positioning, target users, system scope, and major constraints, providing a unified basis for subsequent design, development, testing, and course review.

### 1.2 Project Background

Independent travel planning involves attraction selection, time allocation, route coordination, and guide compilation. Relevant information is scattered across travel-content platforms, map services, and personal records, requiring users to switch between multiple tools and manually organize an itinerary. Fixed travel guides are difficult to adapt to differences in users’ interests, travel pace, and free time. Changes to dates, attractions, or reservations may also require the original plan to be rearranged. Therefore, users need a tool that can centrally manage their requirements, assist in forming a reasonable plan, and support adjustments.

### 1.3 Product Overview

TripWise is a personalized travel itinerary planning and management system for independent travelers. It brings travel requirements, tourism information, geographic route information, and itinerary plans together on a unified platform, helping users gradually turn preliminary travel ideas into date-organized itineraries with generally reasonable temporal and spatial relationships, together with supporting travel guides. Compared with tools that provide only fixed guides or a single map-query function, TripWise focuses more on matching travel plans with personal needs and on continuous management after a plan has been created.

Specifically, travelers enter a destination, dates, and preferences such as daily sightseeing hours and travel pace, and may optionally provide must-visit attractions, optional attractions, or fixed activities. Even if the user does not select attractions in advance, the system can prepare planning data from the destination’s basic candidate locations. After obtaining attraction information, geographic locations, and estimated travel times, AI selects suitable locations and generates a candidate day-by-day itinerary and conflict analysis. Once the result passes TripWise validation, AI generates a written travel guide based on the itinerary. Users can view maps, lock activities, adjust or regenerate part of a plan, and confirm the final version. Platform administrators maintain supplementary attraction information and information sources.

### 1.4 Target Users

- Travelers
  - User characteristics: Travelers who intend to travel independently, seek efficient planning, and wish to retain their personal sightseeing habits.
  - Core needs: Start itinerary planning after entering the destination, travel dates, and preferences for the current trip; optionally add must-visit or optional attractions; flexibly adjust the itinerary during the trip, view daily maps and planned routes, and manage different travel plans.

- System administrators
  - User characteristics: Technical or operations personnel responsible for basic platform operations and the accuracy of public information.
  - Core needs: Manage platform user accounts and exception feedback; maintain supplementary attraction information created by the platform; monitor basic system operation data.

### 1.5 Scope and Boundaries

The first version aims to complete the core closed loop of personal travel planning. It covers preference expression, optional attraction selection, AI location selection and candidate itinerary generation, system constraint validation, guide generation, and plan adjustment. Users may directly ask AI to plan from the destination’s basic candidate locations, or specify must-visit or optional locations through keyword search, basic candidate lists, or personal favorites. The system will not initially implement a recommendation feed based on large-scale user profiles and behavioral data. In the early stage, the project will prioritize selected cities in mainland China and connect to external map services through a unified interface.

Flight, hotel, and ticket transactions, professional navigation, multi-user collaboration, public guide sharing, and budget management are outside the scope of the first version. Given limitations in team size, development time, external services, and information timeliness, the system should prioritize a complete core process, understandable results, recoverable exceptions, and protection of user data. Dynamic travel information should include a source, update time, or verification notice.

## 2. Strategic Analysis

### 2.1 SWOT Analysis

| Category | Analysis |
| --- | --- |
| Strengths (S) | AI can select locations and generate candidate itineraries based on the destination, travel preferences, and optional user-specified attractions, and can generate the corresponding guide after system validation. Draft and formal plans support continuous adjustment and final confirmation. Map data, AI planning, and system validation each have clear responsibilities. |
| Weaknesses (W) | The two-person team has limited development capacity and time; the platform’s self-maintained attraction data has incomplete coverage; the system depends on external APIs. |
| Opportunities (O) | Independent travelers need personalized planning tools with low interaction costs; mature external map and model services can reduce the cost of building foundational capabilities. |
| Threats (T) | Competing products already provide itinerary and map functions; travel information changes rapidly; map and model services may impose limits, increase prices, or become unavailable. |

### 2.2 TOWS Action Plan

| Strategy | Action Plan | Corresponding Deliverables |
| --- | --- | --- |
| SO (Strengths–Opportunities) | Establish a complete closed loop around “express requirements–generate plan–review and adjust–confirm and save,” converting travel preferences into processable planning conditions. | A demonstrable end-to-end process, together with task completion time and satisfaction test records. |
| WO (Weaknesses–Opportunities) | Limit the first group of supported cities and the data scope, reuse map and model interfaces, and have administrators maintain only a small amount of high-quality supplementary data. | A first-city data list, source fields, and external-service adapters. |
| ST (Strengths–Threats) | Differentiate through fixed activities, free time, partial replanning, and information-verification mechanisms, avoiding direct competition with general-purpose map products. | Conflict warnings, partial replanning, update times, and “Verification Required” labels. |
| WT (Weaknesses–Threats) | Control the scope of the first version, prioritize usable core functions, and provide fallback handling for external-service failures. | A clearly defined MVP feature list and handling plans for external-service failures. |

### 2.3 Business Goals and Initiatives

| Goal ID | Business Goal | Measurement | Initiative |
| --- | --- | --- | --- |
| BG-01 | Reduce the barrier to planning an independent trip. | At least 80% of test participants can independently complete input, generation, adjustment, and saving. | Design a concise and coherent “create trip–set preferences–generate plan–adjust and save” process, make attraction selection optional, use consistent status messages and error-recovery methods, and continuously simplify operations through target-user testing. |
| BG-02 | Support different travel paces. | Provide relaxed, compact, in-depth, balanced, and other styles, and allow users to adjust the number of attractions, start and end times, walking preferences, and rest preferences for each trip. | Convert the style selected for each trip into adjustable planning conditions so that the number of attractions, time, walking, and rest preferences jointly affect the generated result. |
| BG-03 | Improve the executability of automatically generated itineraries. | Do not present a plan with overlapping activities, conflicts with fixed activities, or clearly insufficient travel time as a result that can be confirmed without warnings. | Establish a validation mechanism for AI-generated candidate itineraries based on time constraints, fixed activities, and external map data. When a conflict or unsatisfied arrangement is found, provide a warning, reason, and alternative handling option. |
| BG-04 | Ensure that users retain final control over generated results. | A generated result becomes the formal version only after user confirmation; locked activities must not be silently changed by automatic generation. | Use a “current draft + formal plan” management approach. Regeneration updates only the draft, and the formal plan is replaced only after user confirmation. |
| BG-05 | Reduce the risk of misleading users with outdated travel information. | Opening hours, prices, and reservation policies without reliable sources are all shown as “Verification Required.” | Store the source and update time of dynamic travel information, have administrators maintain information status, and consistently label information with insufficient, expired, or unverifiable sources as “Verification Required.” |
| BG-06 | Ensure MVP deliverability. | Complete the core closed loop, map/AI integration, basic administration, integration testing, and demonstration in approximately 10 weeks. | Use staged scope control and milestone acceptance, complete the core closed loop first, and then complete external-service integration, basic administration, testing, and demonstration preparation. |

## 3. MVP Roadmap

![TripWise MVP Roadmap](./assets/tripwise-mvp-roadmap.svg)

| Teaching Weeks | Iteration Focus and Milestone | Main Work | Acceptance Basis |
| --- | --- | --- | --- |
| Weeks 6–7 | M1: Requirements and Overall Design | Confirm the SRS, core use cases, data model, system boundaries, and UI prototypes; define unified interfaces for external map and AI services. | Requirements and scope are reviewed by the team; UI models can connect the main process for demonstration; preliminary interface inputs and outputs are documented. |
| Weeks 8–9 | M2: Basic Business Closed Loop | Implement registration and sign-in, basic profiles, travel-plan and per-trip preference management, attraction search, basic candidate lists, favorites, and optional attraction selection. | Users can create trips and set preferences; add attractions from search results, candidate lists, or favorites and distinguish must-visit from optional attractions, or skip selection and proceed directly to generation; administrators can maintain candidate attractions and sources. |
| Weeks 10–11 | M3: AI Itinerary and Guide Generation | AI first generates a candidate itinerary and conflict analysis from structured travel constraints and map data. After system validation, AI generates a guide based on that itinerary. | Itinerary planning and guide generation can be completed separately; reasons are provided for conflicts or locations that cannot be arranged; invalid itinerary output is not written to the draft, and a validated itinerary is retained if guide generation fails. |
| Weeks 12–13 | M4: Map, Adjustment, and Plan Confirmation | Complete route-map display, AI partial replanning, manual adjustment, draft and formal-plan confirmation, basic administrator functions, and external-service degradation handling. | Routes and times can be checked again after a plan is modified, and the guide is updated after itinerary validation; the draft does not automatically overwrite the formal plan; existing data remains viewable during external-service failures. |
| Weeks 14–15 | M5: Integration, Testing, and Delivery | Complete module integration, performance and exception testing, usability testing with 5–8 target users, defect fixes, document preparation, and course demonstration preparation. | The core process passes acceptance; the Section 7 indicators have test records; unmet indicators, limitations, and follow-up plans are documented. |

## 4. Use Case and Business Process Modelling

### 4.1 Use Case Diagram

The primary actors are travelers and system administrators.

- Travelers: Use UC-01 through UC-09 to complete the core process from entering requirements to confirming a plan.

- Administrators: Use UC-10 and UC-11 to maintain public information, user accounts, feedback, and basic operational information.

External map services and AI services are outside the TripWise system boundary. External services do not have the authority to confirm an itinerary and must not directly modify a user’s formal plan.

- External map services provide data such as places, geographic locations, distances, and estimated travel times.

- AI services generate candidate itineraries and conflict analyses based on structured travel requirements and map results provided by TripWise, and generate guide content only after the itinerary passes system validation.

![TripWise Combined Use Case Diagram](./assets/tripwise-use-case-combined-en.png)

### 4.2 Use Case Overview

| ID and Name | Actors | Brief Description |
| --- | --- | --- |
| UC-01 Register and Sign In | Traveler | The traveler creates an account or signs in with existing credentials. The system authenticates the user and establishes a user session. After sign-in, the system loads only the profile and private travel data that the account is authorized to access. |
| UC-02 Manage Basic Profile | Traveler | View and modify basic profile information such as a nickname, together with necessary account information. |
| UC-03 Create and Manage Trip | Traveler | The traveler enters a destination and dates to create a trip, and may also view, modify, or delete an existing trip. The system maintains the trip’s basic information and the status of its current draft and formal plan. |
| UC-04 Search, Browse, Save, and Select Attractions | Traveler, External Map Service | Attraction selection is optional. The traveler can find locations through manual input, keyword search suggestions, popular/category-based basic lists, or personal favorites; mark them as must-visit or optional; and set fixed reservation times. AI planning can still be started without selected attractions. |
| UC-05 Automatically Generate Itinerary | Traveler, External Map Service, AI Service | The system organizes the destination, dates, time windows, travel preferences, optional user-specified locations, fixed activities, destination candidate locations, and map route data. AI selects suitable locations, arranges the itinerary by day, and analyzes potential conflicts. The system then validates the output structure and key constraints. The result includes activity order, stay and travel times, warnings, and specified locations that could not be arranged together with their reasons. |
| UC-06 Generate Travel Guide | Traveler, AI Service | The system provides AI with a validated structured itinerary and permitted attraction information to generate a written guide corresponding to each day’s arrangements. After structure, reference, and dynamic-information notice validation, the guide is displayed as draft content. |
| UC-07 View Map and Routes | Traveler, External Map Service | The traveler views attraction locations, connecting routes, distances, and estimated travel times by date to better understand the itinerary’s spatial relationships. This function does not provide real-time turn-by-turn navigation. The text itinerary remains available when the map service is unavailable. |
| UC-08 Adjust and Regenerate | Traveler, External Map Service, AI Service | The traveler can lock, move, or replace activities, or request partial adjustments. The system rearranges only the affected part, revalidates routes, times, and guide content, and writes the result to the current draft. |
| UC-09 Confirm and Save Formal Plan | Traveler | After reviewing the itinerary, guide, warnings, and verification-required information in the draft, the traveler decides whether to confirm it. After confirmation, the draft creates or replaces the single formal plan. The system does not retain multiple historical versions. |
| UC-10 Maintain Attraction Data | Administrator | The administrator adds or updates public attraction descriptions, recommended durations, tags, sources, and update times. The system validates required fields and source status. Dynamic information without reliable sources must not be marked as verified. |
| UC-11 Manage Accounts, Feedback, and Operational Information | Administrator | The administrator handles account status and attraction-data error reports, and views basic usage statistics to support platform operations. By default, administrators do not access or modify travelers’ private itineraries. |

### 4.3 Detailed Use Case Specifications

#### UC-03 Create and Manage Trip

Primary actor: Traveler  

Precondition: The user is signed in.  

Trigger: The user chooses to create a new trip, or opens, modifies, or deletes an existing trip from the trip list.

Main flow:

1. The user enters a destination, start date, and end date to create a trip.
2. The system validates required fields and the date range, and creates a trip container.
3. The user enters the trip and continues to set preferences for this trip, including sightseeing hours, travel pace, walking tolerance, transportation mode, and free time.
4. The system displays the trip’s basic information and the status of its current draft and formal plan in the trip list.
5. The user can open an existing trip or modify basic information that has not yet affected the formal plan.
6. When the user deletes a trip, the system displays a confirmation prompt. After the user confirms, the system deletes the trip and its associated data.

Alternatives and exceptions:

- If dates are missing, the date range is invalid, or the destination is empty, the system explains the problem and requests a correction without creating the trip.
- If saving changes fails, the system retains the data from before the modification and prompts the user to retry.
- If the user cancels deletion, the trip, its draft, and its formal plan remain unchanged.

Postcondition: A new trip is successfully created, or an existing trip is updated or deleted according to the user’s action. Trip preferences belong only to the corresponding trip. Each trip retains at most one current draft and one formal plan.

#### UC-04 Search, Browse, Save, and Select Attractions

Primary actor: Traveler

Supporting actor: External Map Service

Precondition: The user is signed in. To add an attraction to a plan, the user must also have created a trip and selected a destination.

Trigger: The user enters the attraction-selection page, enters a keyword, selects a category, or opens saved items.

Main flow:

1. The system displays a popular or category-based basic candidate list for the current destination.
2. The user may enter an incomplete keyword, and the external map service returns search suggestions and results.
3. The system displays the place name, address, category, location, and available supplementary information.
4. The user saves a place, or adds a search result, basic candidate location, or saved place to the current trip.
5. The user marks the selected location as must-visit or optional and may set a fixed reservation time.
6. The system saves information such as the location identifier, priority, and fixed time.

Alternatives and exceptions:

- If no search results are found, the system prompts the user to change the keyword or return to the basic candidate list.
- If the same location is saved or added repeatedly, the system informs the user that the location already exists.
- If the map service fails, the system still displays cached basic candidate lists and saved items, retains selected locations, and provides a retry entry point.

Postcondition: Saved items belong to the current user. The selected-attraction list can be read by the generation module as optional constraints. Even when the list is empty, the user can still start AI planning. The basic candidate list must not be described as a personalized recommendation generated from user profiles or behavioral data.

#### UC-05 Automatically Generate Itinerary

Primary actor: Traveler  

Supporting actors: External Map Service, AI Service  

Precondition: The destination and travel dates are valid, and the user has entered the basic travel preferences required to generate a plan.  

Trigger: The user selects “Generate Plan.”

Main flow:

1. TripWise checks whether the destination, dates, daily time windows, and travel preferences are complete, and reads any must-visit attractions, optional attractions, and fixed activities optionally provided by the user.
2. If the user has not selected attractions, the system prepares candidate locations for planning from platform base data and the external map service according to the destination. If the user has selected attractions, the system also supplements their locations, distances, and estimated travel times.
3. The backend organizes travel constraints, destination candidate locations, optional user-specified locations, and map results into structured planning input.
4. AI selects attractions suitable for the current trip from the available locations, performs day allocation, activity ordering, and stay- and travel-time scheduling, and outputs conflict analysis, specified locations that were not arranged, and the reasons.
5. TripWise validates the returned structure, activity overlaps, time windows, fixed activities, and location references.
6. After validation passes, the system writes the candidate plan to the current draft.

Alternatives and exceptions:

- If sufficient candidate locations or map data cannot be obtained, the system stops generation and retains the user input, while prompting the user to add locations, change the destination, or retry later.
- If AI times out or returns an invalid format, the system rejects the result and allows a retry.
- If the plan violates key constraints, the system explains the problem and returns to editing without displaying the invalid plan as a confirmable result.

Postcondition: The validated AI candidate plan is written to the current draft, while the original formal plan remains unchanged.

#### UC-06 Generate Travel Guide

Primary actor: Traveler  

Supporting actor: AI Service  

Precondition: A candidate itinerary that has passed key-constraint validation exists.  

Trigger: Itinerary generation succeeds, or the user chooses to update the guide.

Main flow:

1. The backend filters the travel preferences, structured itinerary, and attraction information needed to generate the guide.
2. The system invokes the AI service to generate a guide draft corresponding to each day’s arrangements.
3. TripWise validates the returned structure, dates, and attraction references, and checks whether AI presents dynamic information such as opening hours, prices, and reservation policies that has not been verified by reliable sources as certain facts.
4. The system labels the relevant content with information sources or verification-required notices.
5. The system displays a daily overview, attraction descriptions, and travel advice.

Alternatives and exceptions:

- If guide generation times out or returns an invalid format, the system performs a limited number of retries.
- If it still fails after retrying, the system retains the generated structured itinerary and prompts the user to regenerate the guide later or write it manually.

Postcondition: The guide content is associated with the current itinerary draft and does not become formal content until confirmed by the user.

#### UC-08 Adjust and Regenerate

Primary actor: Traveler  

Supporting actors: External Map Service, AI Service  

Precondition: At least one current draft or formal plan exists.  

Trigger: The user locks, replaces, or moves an activity, or requests a partial adjustment such as “make it more relaxed.”

Main flow:

1. If there is no current draft, the system creates an editable draft based on the formal plan.
2. The system records locked conditions and adjustment requirements, and identifies the affected dates and activities.
3. The system obtains route data required for the affected part through the external map service.
4. AI rearranges the affected part and analyzes potential conflicts.
5. TripWise validates the new times, routes, and locked conditions.
6. After validation passes, the system invokes AI to update the affected guide sections and displays the result.

Alternatives and exceptions:

- If locked conditions conflict with each other or the itinerary output fails validation, the system explains the reason and asks the user to make changes.
- If guide updating fails, the system retains the validated adjusted itinerary and allows the user to retry later.
- If an external service fails, the system retains the current draft and editing input.

Postcondition: The adjustment result is written to the single current draft, while the formal plan remains unchanged.

#### UC-09 Confirm and Save Formal Plan

Primary actor: Traveler  

Precondition: A current draft that has passed basic validation exists.  

Trigger: The user selects “Confirm Formal Plan.”

Main flow:

1. The system displays the dates, activities, guide, warnings, and verification-required information in the draft.
2. The user reviews the draft and chooses to confirm it.
3. If a formal plan already exists, the system clearly indicates that this confirmation will replace it.
4. After the user confirms again, the system transactionally saves the current draft as the single formal plan.

Alternatives and exceptions:

- If the user cancels confirmation, the system does not modify the current draft or formal plan.
- If saving fails, the system retains the original formal plan and current draft and prompts the user to retry.

Postcondition: A trip contains at most one current draft and one formal plan. The system does not create or retain recoverable historical versions.

### 4.4 Primary Business Processes

#### 4.4.1 Traveler Itinerary Planning Process

The core process begins when the traveler enters a destination, dates, and travel preferences. Selecting attractions in advance is not required. TripWise checks the necessary input. If the user has not specified locations, the system prepares candidate locations from destination base data and the external map service. If the user has specified must-visit or optional locations, the system treats them as planning constraints and supplements them with location, distance, and estimated travel-time data. The system then organizes dates, time windows, fixed activities, candidate locations, travel preferences, and map results into structured input and provides it to AI for location selection, candidate itinerary generation, and conflict analysis. TripWise first validates the candidate itinerary’s format, activity overlaps, time windows, fixed activities, and location references. If validation fails, it refuses to write the result to the draft and explains the reason. If validation passes, a structured itinerary is created, and AI then generates a guide based on that itinerary. After the guide passes structure, itinerary-consistency, and information-source checks, it is displayed together with the itinerary. If guide generation fails, the validated itinerary is retained and the guide can be retried separately. The user may continue adjusting the current draft or confirm and save the formal plan. When candidate locations or map data are insufficient, or AI planning fails, the system must not fabricate a feasible plan.

![TripWise Core Itinerary Planning Process](./assets/tripwise-core-process.svg)

#### 4.4.2 Administrator Public-Information Maintenance Process

Based on newly obtained information or information-error feedback submitted by travelers, an administrator enters or updates public attraction information. The system checks required fields, sources, and update times. Information that meets the requirements can be published; information that does not is returned to the administrator for correction. This process concerns only public-information maintenance and does not authorize administrators to view travelers’ private itineraries.

![TripWise Administrator Data Maintenance Process](./assets/tripwise-admin-process.svg)

### 4.5 AI Component

The AI component works in two stages. In UC-05, AI receives the current trip’s destination, dates, daily time windows, travel preferences, fixed activities, additional user requirements, destination candidate locations prepared by the system, and any must-visit or optional locations provided by the user. The corresponding locations, distances, estimated travel times, and necessary attraction information are obtained by the TripWise backend and provided together with this input. AI selects suitable attractions from the available locations and outputs a candidate itinerary, conflict descriptions, and specified locations that could not be arranged. TripWise then checks the returned structure, activity overlaps, time windows, fixed activities, and location references. Only after the candidate itinerary passes validation does UC-06 provide the structured itinerary and permitted attraction information to AI to generate a guide draft, after which TripWise checks itinerary consistency, references, and dynamic-information notices. AI does not directly hold map-service keys, call administrative interfaces, access other users’ plans, or modify the database. Confirmation of a formal plan is always completed by the traveler.

![TripWise AI Scope and Human Handoff](./assets/tripwise-ai-boundary.svg)

## 5. Glossary

| Term | Definition |
| --- | --- |
| Trip | A user travel container containing a destination, dates, preferences, optional user-specified locations, a current draft, and a formal plan. |
| Candidate attraction | A location provided to the planning module for selection or arrangement. It may come from a destination’s basic candidate list, external map query results, or an active user selection. |
| Basic candidate list | A selectable attraction list organized by destination, popularity, or fixed category to help users make selections. It is not a personalized recommendation generated from user profiles or behavioral data. |
| Must-visit attraction | A candidate attraction that the user explicitly requires to be prioritized. If it cannot be arranged, the reason must be explained. |
| Optional attraction | A candidate attraction that may be moved to an alternative list when there is insufficient time. |
| Fixed activity | An activity with a confirmed time that must not be moved without authorization during regeneration. |
| Flexible activity | An activity whose date, time, or order may be adjusted within the constraints. |
| Free time | A time period reserved for rest, exploration, or spontaneous decisions. |
| Travel style | A preference configuration such as a slow pace, high intensity, in-depth experience, or balanced flexibility. |
| Time window | The permitted start and end time range for activities on a given day. |
| Transport connection | The route, mode, and estimated duration between adjacent locations. |
| External map service | A service provided by a third-party supplier that supports place search, geocoding, distance, travel time, and optional map display capabilities. This SRS does not specify a particular supplier. |
| Structured itinerary | A machine-verifiable arrangement containing dates, activities, durations, order, and travel times. |
| Travel guide | Daily descriptions, tips, and precautions generated from a structured itinerary. |
| Draft | A generated or edited result that has not yet been confirmed by the user as the formal plan. Each trip retains at most one current draft, and an update directly replaces the old draft. |
| Formal plan (formal version) | The single plan used during the trip after user confirmation. It is replaced when a new draft is confirmed again, and the system does not retain multiple historical versions. |
| Source label | The source and update time associated with dynamic information. “Verification Required” is displayed when the source is insufficient or the information is outdated. |
| Route view | The display of location positions, planned routes, distances, and estimated travel times in TripWise. It does not include real-time traffic guidance or turn-by-turn navigation. |

## 6. Supplementary Specifications

**Usability (NFR-01):** Five to eight first-time target users shall perform the tasks “create a three-day trip and generate directly” and “generate after specifying attractions, adjust, and save.” At least 80% shall complete the tasks independently, the median completion time for a typical task shall not exceed 10 minutes, and the average satisfaction score shall be at least 4/5. Stage progress shall be displayed during generation, and error messages shall explain the cause and recovery method. Complete core operations shall remain available at desktop and mobile widths, and important operations shall require confirmation.

**Security (NFR-02):** All access to private travel data shall require authentication and resource-ownership checks. By default, administrators shall not be authorized to view users’ private itineraries. Credentials and service keys shall be stored only in server configuration and shall not appear in the frontend or logs. HTTPS shall be used for transmission, and passwords shall use a mature one-way hashing scheme. Validation, rate limiting, and least-privilege controls shall be applied to input, output, and administrative interfaces. Audit information shall be recorded for deletion and overwrite operations.

**Maintainability (NFR-03):** Clear module boundaries shall be maintained among accounts, locations, AI planning, system validation, guides, draft/formal-plan status, and external-service adapters. Responses from map and model providers shall be converted into internal data structures. Interface changes shall not require key constraint validation to be rewritten. Input organization, output validation, conflict detection, plan confirmation, and exception branches shall have automated tests. Important requirements shall correspond to test cases.

**Performance (NFR-04):** In the course test environment, with each plan limited to no more than seven days and the candidate-location pool provided to AI limited to no more than 30 locations, 95% of page operations that do not depend on external services shall respond within two seconds. A map search shall return a result or an explicit timeout within five seconds for 95% of requests. Complete plan generation shall return an itinerary or an understandable failure state within 60 seconds for 95% of requests. External-service latency shall be recorded separately to prevent averages from concealing long-tail waits.

**Reliability (NFR-05):** Draft confirmation and formal-plan replacement must be atomic. If an operation fails, the original formal plan and its guide must not be partially overwritten, and the current draft must not be lost. Saved plans shall remain viewable and editable during map- or AI-service failures, but the system shall clearly indicate that new AI itineraries or guides cannot currently be generated automatically. Timeout, duplicate submission, and retry handling shall be idempotent or deduplicated. Testing shall cover network disconnection, interface timeout, invalid AI output, and the absence of a feasible plan.

**AI Accuracy and Checking (NFR-06):** Generated results shall be checked using test scenarios that cover fixed reservations, cross-area transport, infeasible solutions, and dynamic information. An AI-generated candidate itinerary must not add attractions outside the list without authorization and must return parseable dates, locations, order, start and end times, travel times, and conflict descriptions. TripWise shall programmatically check activity overlaps, time windows, fixed activities, and location references. A candidate itinerary that fails validation shall not be written to the current draft. If a guide fails itinerary-consistency, reference, or dynamic-information checks, only the guide output shall be discarded; the validated structured itinerary shall remain valid.

**AI Latency and Cost (NFR-07):** When the model service is operating normally, the target is for 95% of individual itinerary-planning or guide-generation requests to complete within 30 seconds. If a request exceeds 45 seconds, the system shall indicate a timeout and allow a retry. The system shall record the call type, number of calls, input and output size, estimated cost, and number of failed retries, and shall allow per-call and cumulative budget limits to be configured according to actual provider pricing. When a limit is reached, the system shall reduce unnecessary context, stop automatic retries, or notify the user, and must not silently increase call costs.

**Autonomy and Human Confirmation (NFR-08):** The system may invoke map and AI services to generate candidate itineraries, analyze conflicts, generate guide drafts, and mark items requiring verification. Creating or replacing a formal plan, deleting a trip, and publishing public information must be performed by the corresponding user or administrator. AI must not bypass TripWise output validation or write directly to the current draft or formal plan.

**Privacy (NFR-09):** Model requests shall send only the destination, dates, time windows, preferences, candidate-location pool, optional user-specified locations, fixed activities, map-route results, and necessary instructions required for location selection, itinerary arrangement, and guide generation for the current plan. They shall not send passwords, email addresses, other plans, or complete personal profiles. The map service shall receive only the location information needed to complete place and route queries. The interface shall inform users of the categories of data sent to third parties. Logs shall not store keys or complete private guide text. Data retention, deletion, and third-party processing rules shall be checked against the actual service agreements during implementation.

## 7. UI Design and Interface Description

This section mainly presents the core interface design and interaction models of the TripWise travel itinerary planning application. The overall UI design follows principles of clarity and efficiency, using a fresh green color that fits the travel theme as the primary color to create a simple and comfortable visual experience. In interaction design, the system uses a global navigation bar, a multi-step wizard, and a linked “map–list” view to simplify user operations, reduce interaction cost, and support the complete process from inspiration exploration and personalized customization to itinerary planning and route arrangement.

This section focuses on five core pages: the home page, the trip creation and preference settings page, the travel-attraction selection page, the itinerary details and route arrangement page, and the attraction discovery page. The main functions, interface layout, and interaction design of these five pages are described below.

### 7.1 Home Page

Interface function: The system’s core entry point and personal dashboard, providing itinerary management and functional navigation.

Main content: A global navigation bar and search entry are placed at the top of the page. The main visual area displays a welcome message and provides a “Create New Plan” shortcut button so that users can quickly start itinerary planning. The lower part of the page contains a “My Travel Plans” list. Cards display trips that are being planned, upcoming, or completed, together with key information such as travel time, number of companions, and status labels, allowing users to quickly understand itinerary progress and continue editing or viewing existing plans.

![img](assets/tripwise-ui-1.png)

### 7.2 Trip Creation and Preference Settings Page

Interface function: The parameter-collection page in the multi-step wizard and the first step in customizing a personalized travel itinerary.

Main content: A step progress bar at the top of the page clearly shows the current point in the customization process and the overall progress. The main body includes basic information input (plan name, destination city, departure date, and end date), travel-style selection (relaxed, compact, in-depth, and balanced), interest-preference tags (natural scenery, history and culture, and others), daily pace settings (target number of attractions per day and sightseeing start and end times), and transport and rest preference settings. Collecting the user’s basic information, interest preferences, and travel habits provides a basis for subsequent personalized itinerary generation and intelligent arrangement.

![img](assets/tripwise-ui-2.png)

### 7.3 Travel-Attraction Selection Page

Interface function: Uses linked map and attraction-list views to help users filter, mark, and manage travel attractions, serving as the second step in customized itinerary planning.

Main content: The page uses a multi-region layout. The left side provides attraction search and category-tag filtering so that users can quickly find attractions by destination and interest. The center uses an interactive map to show the geographic locations of attractions, helping users intuitively understand their spatial distribution. The right panel counts and categorizes the user’s selected “must-visit attractions” and “optional attractions” in real time and supports attraction-priority adjustment. Attraction selection is not a precondition for generation: users may add specified locations or start AI planning without selecting any location. In the latter case, the system prepares destination candidate locations and allows AI to complete location selection and itinerary generation. Guide generation begins only after the system validates the candidate itinerary.

![img](assets/tripwise-ui-3.png)

### 7.4 Itinerary Details and Route Arrangement Page

Interface function: Displays the system-arranged detailed daily itinerary and its visualized route, while providing itinerary viewing, editing, and adjustment functions.

Main content: The page uses a multi-region layout. The left side displays the validated daily attraction order, sightseeing times, and estimated stay durations by day (Day 1, Day 2, and so on). The center presents attraction locations and planned routes on a map. The right side displays the corresponding guide, attraction information, conflict warnings, and verification-required information. If guide generation fails, the page retains the structured itinerary and provides a separate retry entry point. The “Complete Planning” button in the upper-right corner starts the confirmation process, and users can also adjust a single day’s itinerary. Affected guide content is updated only after the adjusted itinerary passes validation again.

![img](assets/tripwise-ui-4.png)

### 7.5 Attraction Discovery Page

Interface function: Provides an entry point for attraction inspiration, search, and browsing, helping users discover attractions of interest and add sightseeing options to a travel plan.

Main content: The page provides destination switching and a keyword search box, allowing users to find attractions according to their destination or interests and quickly filter content through popular exploration tags such as natural scenery and ancient temples. The lower part of the page displays selected attractions in a grid of cards containing ratings, brief descriptions, and recommended visit durations, helping users quickly understand attraction characteristics. Users can also save attractions of interest or add them to a travel plan by clicking “Add to Itinerary,” creating a convenient connection from attraction exploration to itinerary planning.

![img](assets/tripwise-ui-5.png)

## 8. References

1. Karl Wiegers and Joy Beatty, [*Software Requirements*, 3rd ed.](https://www.microsoftpressstore.com/store/software-requirements-9780735679665), Microsoft Press, 2013.

   **Annotation:** This book provides practical guidance on eliciting, documenting, validating, and managing software requirements. It serves as a reference for structuring TripWise's business, user, functional, and quality requirements. Its methods also inform the development of use-case descriptions, exception flows, measurable non-functional requirements, and connections between project goals, requirements, diagrams, and acceptance criteria.

3. José Ruiz-Meza and Jairo R. Montoya-Torres, [*A Systematic Literature Review for the Tourist Trip Design Problem: Extensions, Solution Techniques and Future Research Lines*](https://doi.org/10.1016/j.orp.2022.100228), *Operations Research Perspectives*, vol. 9, 2022.

   **Annotation:** This paper reviews tourist trip planning models, constraints, and optimization techniques. It provides a theoretical foundation for TripWise's personalized itinerary planning, particularly the consideration of tourist preferences, attraction opening hours, travel times, and multi-day scheduling. Its findings support the design of feasible itineraries that balance user interests with practical travel constraints.

4. Kwan Hui Lim, Jeffrey Chan, Christopher Leckie, and Shanika Karunasekera, [*Personalized Trip Recommendation for Tourists Based on User Interests, Points of Interest Visit Durations and Visit Recency*](https://doi.org/10.1007/s10115-017-1056-y), *Knowledge and Information Systems*, vol. 54, no. 2, pp. 375–406, 2018.

   **Annotation:** This paper proposes PersTour, a personalized trip recommendation approach that considers user interests, attraction popularity, visit durations, and travel time constraints. It provides a research basis for TripWise's preference-based attraction selection and itinerary planning. Its findings also support considering individual travel preferences and estimated visit durations when generating personalized itineraries.

## 9. Team Member Contributions

| Member | Student ID | Main Contributions |
| --- | --- | --- |
| 钮兰淇 | 2451691 | Completed the design and revision of the MVP roadmap, wrote the use case specifications, and created the use case diagram, business activity diagrams, and AI-assisted planning boundary diagram series. |
| 邓佳佳 | 2452867 | Designed interface models for registration and sign-in, trip creation, itinerary planning, itinerary viewing, and attraction exploration, and checked the consistency of the interface design with the use cases and business processes. |
| Jointly completed | — | Document purpose, project background, product overview, target users, and system scope; SWOT/TOWS analysis, business goals, and corresponding initiatives; domain terminology; and non-functional requirements for performance, security, reliability, usability, compatibility, and maintainability. |

## 10. AI Tools Reflection

### 10.1 Tool Chain

| Tool | Specific Use |
| --- | --- |
| OpenAI Codex | Assisted in establishing the SRS structure according to the course requirements and project draft, organizing and rewriting section content, and checking the consistency of terminology and functional boundaries. It was also used to generate and modify SVG diagrams and identify ambiguous, missing, or conflicting requirement statements. |
| Doubao | Used to look up professional concepts in requirements engineering, use cases, and business-process modelling; assist with Chinese–English translation; and provide references for the wording of selected terms and sentences. |
| Gemini 3.8 Flash | Used to expand ideas, propose supplementary suggestions for section content, requirement scenarios, and explanatory perspectives, and help compare different wording options. |

### 10.2 Cost

- **Subscription fees:** OpenAI Codex costs CNY 125 per month. Doubao and Gemini 3.8 Flash were both used in their free versions, so they incurred no additional subscription fees.
- **Human working hours:** Niu Lanqi spent approximately 8 hours and Deng Jiajia spent approximately 8 hours, for a total of approximately 16 hours, including requirements discussion, AI interaction, content revision, diagram adjustment, and final checking.

### 10.3 Pros / Cons

| Tool | Strengths | Limitations |
| --- | --- | --- |
| OpenAI Codex | Can quickly reorganize long documents, unify terminology, supplement exception flows, and update related sections together. It can also directly maintain Markdown and vector-image source files, reducing repeated formatting work. | May introduce unconfirmed functions or misinterpret existing requirements. Generated vector images may still contain overlapping text, broken lines, incorrect connections, or inaccurate semantic expressions. |
| Doubao | Convenient for Chinese-language interaction and suitable for quickly explaining professional concepts, translating terminology, and adjusting sentences to make some explanations easier to understand. | Not good at handling complex tasks. |
| Gemini 3.8 Flash | Can quickly propose different analytical perspectives and content supplements, helping identify scenarios that were not fully explained in the initial draft. | Expanded content may exceed the MVP scope or treat ideas as confirmed requirements. Suggestions still need to be filtered against course requirements, the project schedule, and development complexity. |

### 10.4 Verification

The team did not directly treat AI output as final requirements. Instead, it verified the output in the following ways:

1. Generated content was compared with the course requirements, SRS document requirements, and original concept description. When inconsistencies were found, team members confirmed and revised the content.
2. New functions, scope, and system boundaries suggested by AI were discussed by the team, and only content consistent with TripWise’s positioning, MVP schedule, and implementation capacity was retained.
3. After each modification, manual reading and full-text searches were used to check whether terminology, use case IDs, actors, preconditions, business processes, AI scope, and the rules for drafts and formal plans remained consistent throughout the document.
4. AI-generated or AI-modified SVG diagrams were manually previewed to check text, connectors, boundaries, reading order, and business logic. Overlaps, broken lines, or misleading relationships were revised when found.

### 10.5 Enhancement

Based on AI-generated document drafts and suggestions, the team filtered, corrected, and extended the content to make the project requirements clearer and consistent with the actual development scope. Enhancements included but were not limited to:

- removing account-level default travel preferences and the trip-copy function;
- using a “current draft + single formal plan” approach instead of retaining multiple historical versions;
- allowing users to skip preselecting attractions and let AI complete location selection and itinerary planning;
- distinguishing UC-05 itinerary generation from UC-06 guide generation;
- supplementing AI-use boundaries for structured input, programmatic validation, draft retention after failures, and final traveler confirmation; and
- manually adjusting the layout, text, and connectors of AI-generated diagrams to eliminate overlaps, broken lines, and misleading connections, and revising content that did not conform to the business logic.

### 10.6 Artifacts

This project primarily interacted with AI tools through prompts to assist with requirements analysis, document revision, and model drawing. The representative prompts below reflect the analysis and modification of specific issues during the actual work. The prompts have been appropriately organized and are not complete conversation records.

**Prompts**

1. System Functional Scope and Requirements Reasonableness Check

“Check whether TripWise’s current functional design is reasonable, focusing on the development schedule and practical implementation difficulty of a course project. Do not simply increase the number of functions. Instead, determine whether the existing functions can form a complete business process, and identify functions that are unnecessary or outside the MVP scope.”

2. Division of Responsibilities Between Itinerary Generation and Guide Generation

“Check whether UC-05 itinerary generation and UC-06 guide generation overlap functionally. Clarify which tasks are processed by system programs, which are completed by AI, and how generated results are validated. Pay particular attention to ensuring that an AI-generated written guide cannot directly change confirmed itinerary times or attraction order.”

3. State Rules for Draft and Formal Plans

“The system currently uses a ‘current draft + single formal plan’ approach and does not need to retain multiple historical versions. Check whether the relevant requirement descriptions, use cases, and business processes are consistent. Clarify the state changes when users adjust a plan, save a draft, and confirm a formal plan, and avoid contradictory rules.”

4. Business Process Diagram Logic and Diagram Revision

“Check the logical relationship between ‘user adjusts itinerary’ and ‘user confirms itinerary’ in the itinerary-planning business activity diagram. Confirmation should proceed directly to the save process, while adjustment should return to the corresponding step. Modify the decision nodes and connectors in the SVG diagram, and check for overlapping text, broken lines, and incorrect connections.”

5. UI Page Layout and Functional Completeness Check

“The TripWise trip-creation page is planned to include basic information, travel style, interest preferences, daily pace, and transport and rest settings. Check whether these elements are grouped reasonably and whether anything is missing or duplicated, and provide suggestions for the positions of page layouts, form controls, and action buttons.”

All AI-assisted generated or modified content was checked by team members and incorporated into the final submission only after being adjusted according to the actual requirements.
