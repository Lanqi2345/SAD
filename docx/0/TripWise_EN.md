# TripWise — A Personalized Travel Itinerary Planning and Management System

**Team Name:** course project 5

**Team Members:**  钮兰淇 2451691  邓佳佳 2452867

[TOC]

## 1. Background and Motivation

### 1.1 Project Background

As independent travel becomes increasingly popular, more travelers want to create personalized travel plans based on their interests, available time, and travel habits.

At present, travelers usually need to use multiple platforms to plan a trip. For example, they may use travel guide websites to learn about attractions, map applications to check locations and transportation routes, and notes, calendars, or spreadsheets to organize daily itineraries.

This approach causes problems such as fragmented information, cumbersome operations, and inconvenient itinerary adjustments.

In addition, traditional travel guides usually provide relatively fixed recommended routes, making it difficult to accommodate different preferences for travel pace. Some travelers want to visit more attractions within a limited time, while others prefer a slower pace with sufficient time for rest and free exploration.

Therefore, we plan to develop TripWise, a travel planning system that automatically generates personalized itineraries and travel guides from the user's destination, travel dates, must-visit attractions, and personal preferences.

### 1.2 Problems to Be Addressed

1. **Fragmented travel information:** Travelers need to switch between multiple platforms to find attraction locations, descriptions, and transportation information.
2. **Lack of personalization:** Fixed travel guides cannot easily adapt to different travel interests and preferred travel paces.
3. **Cumbersome itinerary generation:** Travelers must manually distribute attractions across dates and arrange activity order, transportation, and visit duration.
4. **High adjustment cost:** After changing one attraction, travelers may need to recalculate the day's activity order, schedule, and transportation routes.
5. **Lack of flexible arrangements:** Traditional detailed schedules may not suit travelers who want to explore a city freely.

### 1.3 Project Objectives

This project aims to build a software platform that integrates travel location search, supplementary travel information, personal preference management, intelligent itinerary generation, AI guide generation, itinerary adjustment, and map-based route display.

The system is intended to help travelers create plans that match their personal habits more easily while making changes and adjustments more convenient throughout the trip.

**Core project concept: The user decides where to go, while the system organizes those places into a reasonable, executable itinerary and guide that matches the user's habits.**

## 2. Target Users and Scope

### 2.1 Target Users

The system defines two primary user roles.

**(1) Tourist**

- Register, sign in, and manage personal information.
- Set travel interests and travel styles.
- Search for destinations and attractions.
- Save favorite places.
- Enter travel dates, must-visit attractions, fixed activities, and travel preferences.
- Automatically generate daily itineraries, attraction order, visit times, and transportation connections.
- View, adjust, or regenerate daily itineraries and free-time periods.
- View maps, routes, and travel times.
- Use AI to create personalized guides from automatically generated itineraries.
- Review, edit, regenerate, and save different itinerary and guide versions.
- Save and modify travel plans.

**(2) Administrator**

- Manage platform users.
- Maintain supplementary attraction information created by the platform.
- Manage attraction categories and travel tags.
- Review or update travel information.
- Handle error reports submitted by users.
- View basic operational information.

### 2.2 Project Scope

TripWise is initially positioned as a personal intelligent travel planning and management platform. Its main focus is travel information integration, personal travel preferences, candidate-attraction input, automatic daily itinerary generation, AI guide generation, result adjustment, and map-based route display.

The system does not directly provide flight, hotel, or attraction ticket purchasing services, nor does it need to develop its own mapping or navigation system.

To control the development workload, the first version will prioritize travel scenarios in selected cities in mainland China and will use third-party mapping services for location search and route queries.

**Budget management**, **multi-user collaboration**, and **public guide sharing** will be treated as future extensions.

## 3. Proposed Solution

### 3.1 Core Functions

TripWise consists of the following seven interconnected core modules. Together, they support a complete process ranging from preference settings and itinerary planning to guide generation and use during a trip.

#### 3.1.1 User and Travel Preference Management

The system allows users to configure their travel habits, including:

- Preferred travel categories, such as natural scenery, history and culture, food, and urban exploration.
- The expected number of attractions to visit each day.
- Preferred daily start and end times.
- Acceptable walking distances and transportation times.
- The amount of time to reserve for rest and free exploration.

The system provides four default travel styles:

**Relaxed Travel:** Fewer attractions are scheduled each day, with more time reserved for rest and free exploration.

**Intensive Travel:** More attractions are arranged within a reasonable time frame for travelers who want to make full use of their trip.

**In-depth Travel:** The itinerary focuses on a smaller number of attractions, allows longer stays, and emphasizes cultural and local-life experiences.

**Balanced Travel:** The itinerary maintains a balance among sightseeing, rest, and free activities.

These styles are not strict restrictions. Users can modify their preferences at any time, and the system mainly assists planning through suggestions.

#### 3.1.2 Travel Location Search and Information Management

The system uses the Amap API for travel location search and geolocation.

The main functions include:

- Searching for attractions by city or keyword.
- Retrieving basic information such as place name, address, latitude, and longitude.
- Displaying search results on a map.
- Viewing basic attraction descriptions and supplementary information.
- Saving places as favorites.
- Adding attractions to a selected travel plan.

This project combines third-party geographic information with travel content maintained by the platform.

Amap provides geographic information services such as location search, geolocation, and transportation routes.

TripWise maintains independent travel content, including short attraction descriptions, recommended visit durations, travel tags, and reference suggestions for different travel styles.

Platform administrators can update this supplementary information and record its source and last-updated time.

Information that may change, such as opening hours, ticket prices, and reservation requirements, is displayed only when a reliable source is available, thereby avoiding the presentation of unverified data.

#### 3.1.3 Travel Plan Management

Users can create multiple independent travel plans.

Each plan contains:

- Trip name.
- Destination.
- Start and end dates.
- Travel style and personal preferences.
- Daily itinerary.
- Trip status.

Users can create, save, edit, copy, or delete their travel plans and view their history.

A travel plan may have a status such as Draft, Planned, In Progress, or Completed, making it easier to manage the complete travel process.

#### 3.1.4 AI-Powered Itinerary and Guide Generation

**This is the central business function of TripWise.**

Users do not need to begin with a blank calendar and manually arrange an itinerary. After the user enters a destination, travel dates, desired attractions, and personal preferences, the system automatically generates a day-by-day itinerary with reasonable timing and transportation connections, together with a readable travel guide.

Users can provide the following inputs:

- Destination and travel start and end dates.
- Must-visit attractions and optional or saved places.
- Preferred daily start and end times.
- A travel style such as relaxed, intensive, in-depth, or balanced.
- Reserved fixed activities whose times cannot be changed.
- Preferences for transportation, walking distance, rest, and free-exploration time.
- Additional requirements such as “add food recommendations” or “emphasize cultural experiences.”

Using attraction locations, recommended visit durations, opening information, distances, and estimated travel times, the system:

- Distributes candidate attractions across the available dates.
- Determines the daily visit order, estimated arrival time, and visit duration.
- Schedules transportation time and reserves periods for rest and free activities.
- Avoids conflicts with fixed activities and checks itinerary density and route feasibility.
- Explains when all attractions cannot fit and moves lower-priority places to an optional list rather than producing an impossible itinerary.
- Generates daily themes, attraction descriptions, visit tips, transportation connection suggestions, and important notes.
- Marks time-sensitive information such as opening hours, ticket prices, and reservation policies as “verification required” and displays available sources and update times.

The generation process is as follows:

1. The user enters the destination, dates, must-visit attractions, fixed activities, and travel preferences.
2. The system obtains and checks attraction information, geographic locations, recommended visit durations, and route data.
3. The itinerary planning module generates a structured schedule from the date range, time constraints, attraction distances, and travel style.
4. The system detects time conflicts, insufficient transportation time, and excessive itinerary density, adjusting the order or moving attractions to an optional list when necessary.
5. The AI service generates a natural-language guide from the validated structured schedule.
6. The system validates the result and presents the itinerary, map route, guide content, and information requiring verification.

Itinerary times and activity order must not be generated freely by a large language model alone. TripWise business rules and map data handle calculable constraints, while AI primarily interprets additional user requirements, organizes content, and produces the natural-language guide. This design balances automation, feasibility, and information reliability.

#### 3.1.5 Itinerary Adjustment and Version Management

Automatically generated results are initially treated as proposals awaiting confirmation, and the user retains final control. The system supports:

- Locking attractions, dates, or fixed activities that the system must not change.
- Adding, deleting, or replacing attractions and moving activities between dates.
- Manually adjusting activity times, estimated visit durations, and daily activity order.
- Regenerating the entire plan or a selected day using instructions such as “more relaxed,” “more intensive,” or “less walking.”
- Recalculating routes, checking conflicts, and updating affected guide sections after a change.
- Comparing, saving, and restoring different itinerary and guide versions.
- Marking a proposal as the official itinerary after user confirmation; regeneration never directly overwrites a confirmed version.

The system categorizes activities as fixed activities, flexible activities, and free time. Fixed activities have start times that should not be changed casually, flexible activities may be reordered by the system or user, and free time is reserved for rest, exploration, or last-minute plans. This classification allows automatic generation and user adjustment to work under the same rules.

#### 3.1.6 Map and Route Management

The system uses the geographic information capabilities provided by Amap to support automatic itinerary generation, feasibility checks, and navigation during travel.

The main functions include:

- Marking itinerary attractions on a map.
- Displaying attraction locations by date.
- Querying transportation routes between attractions.
- Retrieving estimated distances and travel times.
- Providing distance and travel-time data to the planning module so it can automatically group attractions and determine visit order.
- Warning about route problems after generation and supporting further user adjustments.
- Allowing users to return from the map view to the itinerary editing interface.

For example, if a generated result places two distant attractions in consecutive time slots, the system uses the travel time returned by the map service to detect an insufficient connection and either reorder the activities or display a warning.

The map service provides geographic and transportation data, TripWise uses that data to generate and validate the itinerary, and the user confirms the final plan.

#### 3.1.7 Platform Administration

Administrators maintain public travel information and basic operational functions on the platform.

The main responsibilities include:

- User account management.
- Maintenance of platform-created supplementary attraction information.
- Management of attraction categories and travel tags.
- Management of attraction information sources and update times.
- Processing user feedback and incorrect-information reports.
- Basic usage statistics.

Administrators should not have default access to or modification rights over private travel plans belonging to ordinary users.

### 3.2 Key Features

TripWise's key features are not isolated functions but product differences created by the combination of its core functions:

1. **A complete plan generated from candidate attractions:** The user provides only the destination, dates, desired attractions, and preferences, and the system automatically handles daily distribution, timing, order optimization, transportation connections, and guide generation.
2. **Travel-style-driven personalization:** The system converts relaxed, intensive, in-depth, and balanced travel styles into concrete constraints such as daily attraction count, activity duration, transportation tolerance, and free time.
3. **Coordination of rules, map data, and AI:** Business rules and map data keep the itinerary feasible in time and space, while AI interprets additional requirements and converts the structured schedule into a natural-language guide.
4. **Map and itinerary integration:** The system displays daily attractions on a map, uses a third-party map service to check distances and travel times, and warns about time conflicts or unreasonable consecutive arrangements.
5. **A balance between automatic generation and user control:** The system first creates a complete executable proposal, after which users may lock, replace, move, or regenerate selected content and choose the final version.
6. **Verifiable information and end-to-end management:** Dynamic information includes sources, update times, or verification notices, and the system supports the full workflow from requirements input and automatic generation to confirmation, adjustment, and use during travel.

### 3.3 Usability Goals

The primary usability goals are learnability, ease of operation, clear feedback, and error recovery. The following metrics will be used for evaluation:

- **Learnability:** A first-time user without training should be able to complete the basic process of creating a three-day trip, setting preferences, adding attractions, and saving the itinerary within 10 minutes.
- **Task success rate:** At least 80% of test users should independently complete core tasks such as entering travel requirements, automatically generating an itinerary and guide, adjusting the result, and saving the official plan.
- **Operational efficiency:** After entering the destination, dates, and candidate attractions, a user should be able to obtain and save a complete plan within 3 minutes. Common locking, replacement, movement, and regeneration operations should require no more than three primary clicks or drag actions.
- **Visibility of system status:** Map queries, route calculations, and AI generation should display clear loading states. After an operation succeeds, fails, or times out, the system should promptly show the result and suggested next step.
- **Error prevention and recovery:** Important actions such as deleting or overwriting a confirmed plan require confirmation. Edited content supports cancellation or recovery, and generation failure must not cause the loss of user input, existing versions, or manually edited content.
- **Interface consistency and readability:** Pages use consistent date, activity type, button, and status indicators. Core text remains clearly readable in both desktop and mobile browsers.
- **User satisfaction:** After usability testing, the target average satisfaction score for the core workflow is at least 4 out of 5. Low-scoring tasks will be recorded as input for later iterations.

## 4. Typical User Scenario

Suppose a traveler plans a three-day trip to Shanghai and wants to explore the city at a relatively relaxed pace.

**Step 1: Create a Trip**

The user enters “Shanghai” as the destination, sets the travel dates, and selects “Relaxed Travel.”

**Step 2: Set Preferences**

The user wants to visit approximately two major attractions per day and preserve sufficient time for free exploration.

**Step 3: Select Desired Attractions**

The user searches TripWise for places such as the Bund, Shanghai Museum, and Wukang Road, and marks Shanghai Museum as a must-visit attraction. The system calls the Amap API to retrieve places and geographic locations and displays supplementary information maintained by the platform.

**Step 4: Automatically Generate the Itinerary and Guide**

The user selects “Generate Plan.” The system distributes the selected attractions across three days, determines visit order from distances, recommended durations, daily start and end times, and the relaxed-travel preference, adds transportation, rest, and free-exploration periods, and generates the corresponding daily guide.

**Step 5: Review the Generated Result**

The system displays each day's attraction order, estimated times, transportation connections, free-time periods, and guide content in list and map views. It also flags possible time conflicts, information requiring verification, and attractions that could not be scheduled and were moved to the optional list.

**Step 6: Adjust or Regenerate**

The user considers the second day too intensive, locks Shanghai Museum, and asks the system to regenerate that day with the requirements “more relaxed” and “less walking.” The system recalculates the route and updates the relevant guide content. For dynamic information such as opening hours, ticket prices, or reservation requirements, the system asks the user to verify the information through the listed sources.

**Step 7: Confirm and Save**

The user confirms the result and saves it as the official plan. The system retains earlier generated versions for comparison or restoration.

**Step 8: Use During the Trip**

During the trip, the user can view the current day's itinerary, make temporary adjustments, or use Amap for navigation.

This scenario represents the complete core workflow of TripWise:

**Create trip → Set preferences → Select attractions → Automatically generate itinerary and guide → Review and adjust → Confirm and save → Use during travel.**

## 5. Market Context and Differentiation

Existing products include travel itinerary management applications such as Wanderlog and TripIt, as well as mature location-service platforms such as Amap.

Wanderlog provides itinerary planning, maps, routes, and travel management. TripIt focuses on integrating travel reservation information and organizing itineraries. Amap provides place search, maps, and navigation services.

These products demonstrate that travel planning is already a field with mature solutions. Therefore, this project does not treat basic travel itinerary management as a unique innovation.

TripWise plans to explore the following product characteristics:

**1. Travel Style as the Central Concept**

Instead of making itineraries as compact as possible, the system treats relaxed, intensive, and in-depth travel styles as important preferences, helping users create plans that match their own habits.

**2. Support for Flexible Itineraries**

Free activities, rest, and adjustable activities are treated as formal itinerary content, so users are not required to assign a fixed attraction to every time slot.

**3. Integration of Travel Information and Itinerary Management**

Amap provides geographic information, while TripWise manages supplementary travel content, personal preferences, and travel plans, forming a unified workflow.

**4. From Attraction Input to an Automatically Generated Trip**

Users do not need to assign every daily time and activity order themselves. The system directly transforms their selected attractions into an executable plan containing dates, times, routes, and rest periods.

**5. A Balance Between Automatic Generation and User Control**

The system completes the initial planning and guide generation, while the user defines must-visit attractions, locks fixed activities, adjusts the result, and confirms the final version. This reduces manual planning effort without taking control of the trip away from the user.

## 6. Preliminary Technical Approach

### 6.1 Platform and Technology Selection

The project plans to use a frontend-backend separated web application architecture.

**Frontend:**

- React + TypeScript.
- Ant Design or another mature UI component library.
- Responsive layout supporting desktop and mobile browsers.

**Backend:**

- Python + FastAPI.
- Business logic for user management, travel management, constraint processing, automatic itinerary generation, conflict detection, and version management.

**Database:**

- PostgreSQL.
- Storage of users, travel preferences, travel plans, daily activities, and supplementary attraction information created by the platform.

**External Map Services:**

- Amap JavaScript API.
- Amap Web Service API.
- Primarily used for map display, place search, and route queries.

**AI Services:**

- A replaceable large language model service interface for understanding natural-language requirements and generating travel guide text.
- Structured prompts containing user preferences, generated schedules, and verified place information.
- A fixed JSON output structure, with the backend responsible for format validation, factual constraints, sensitive-information filtering, and result version management.

**Development and Deployment:**

- Git + GitHub.
- Docker.
- Testing tools such as Pytest.

### 6.2 System Design Approach

The system uses a modular monolithic architecture. User management, travel content management, travel management, itinerary planning, guide generation, version management, and map service integration are divided into independent business modules.

For external service integration, the system defines unified map-service and AI-service interfaces so that business logic does not directly depend on the response format of a particular provider.

The database stores TripWise's user preferences, itinerary arrangements, and original platform content. Third-party place data is stored and displayed in accordance with the applicable service agreements.

### 6.3 Division of Responsibilities Between the System and External Services

**Amap is responsible for:**

- Place search and geolocation.
- Map display.
- Route queries.
- Distance and estimated transportation time.

**TripWise is responsible for:**

- User accounts and travel preferences.
- Supplementary travel content and administrator maintenance.
- Travel plan creation and storage.
- Generating daily itineraries from time constraints, attraction priorities, and route data.
- Daily itinerary adjustment and version management.
- Fixed, flexible, and free-time activity management.
- Time conflict detection.
- Itinerary density and travel-style reminders.
- Preparing a validated structured schedule for the AI.
- Validating and saving AI-generated guide content.

This division reduces duplicate development and highlights the value of TripWise's own business system.

**The AI service is responsible for:**

- Understanding additional natural-language requirements from the user.
- Generating guide content from the validated schedule supplied by TripWise.
- Rewriting a specified date or section according to user instructions.
- Returning structured content without independently calculating routes or directly modifying confirmed itineraries or third-party place data.

## 7. Team Organization and Project Plan

### 7.1 Team Organization

The project is planned for a two-person team.

**Member A:**

- User requirements analysis.
- Frontend interface and interaction design.
- Travel requirement input, automatically generated results, and itinerary adjustment interfaces.
- Itinerary and guide version comparison, confirmation, and editing interfaces.
- Interface testing and user experience improvement.

**Member B:**

- Backend business logic development.
- Database and API design.
- Amap service integration.
- Itinerary generation rules, route data processing, and conflict detection.
- AI service abstraction, prompt templates, result validation, and data management.

Both members will jointly complete system architecture design, requirements reviews, testing, and project documentation.

This is an initial division of work and may be adjusted according to the actual technical abilities of the team members.

### 7.2 Development Method

The team plans to use a lightweight Scrum agile development method and implement the system through short iterations.

The team plans to use:

- GitHub for code and version management.
- GitHub Issues / Projects for development task management.
- Figma for interface prototypes.
- Draw.io or Mermaid for system modeling.
- Shared documents for requirements and design decisions.

### 7.3 Preliminary Development Schedule

The expected development period is approximately 10 weeks.

**Weeks 1–2: Requirements Analysis and Design**

Complete requirements elicitation, user scenarios, functional requirements, business processes, and system architecture design.

**Weeks 3–4: Basic Business Function Development**

Implement user registration and sign-in, travel plan management, and travel location search.

**Weeks 5–6: Automatic Itinerary Generation and Guide Prototype**

Implement travel-style and constraint input, attraction distribution across dates, visit-order generation, activity classification, and time-conflict detection. Complete structured prompts, the guide generation interface, and the first end-to-end generation prototype.

**Weeks 7–8: Map Integration, AI Improvements, and Administration**

Implement Amap integration, route queries, transportation-time calculations for automatic planning, itinerary-map synchronization, and a basic administrator interface. Improve partial regeneration, plan version management, exception handling, and information-verification notices.

**Weeks 9–10: Testing and System Improvement**

Complete module integration, AI output validation and fallback testing, exception testing, and interface optimization. Invite 5–8 target users to perform typical tasks; record task success rates, completion times, error counts, and satisfaction; and make final improvements before the demonstration.

## 8. Expected Challenges and Risks

### 8.1 Technical Risks

**(1) Accuracy and Completeness of Travel Information**

Amap mainly provides geographic information, while detailed attraction descriptions, opening hours, and ticket requirements may be incomplete or may change.

Mitigation: Use supplementary travel information maintained by the platform, record information sources and update times, and avoid guaranteeing the accuracy of information that cannot be confirmed.

**(2) Dependence on Third-Party Map Services**

Map APIs may have request quotas, access restrictions, costs, or service outages.

Mitigation: Encapsulate the map service interface, comply with API service agreements, and retain text-based itinerary viewing and editing when the map service is unavailable.

**(3) Personalized Travel Style Design**

Travelers have different requirements for pace and flexibility, and a single fixed set of itinerary rules cannot accommodate every user.

Mitigation: Combine preset travel styles with custom preferences and treat itinerary density as a recommendation rather than a mandatory restriction.

**(4) Itinerary Time Conflicts and Feasibility**

Attraction activities may overlap in time or may not be feasible because the available transportation time is insufficient.

Mitigation: Use business rules to detect activity overlaps and generate and validate the itinerary with estimated times returned by the map route service. When all constraints cannot be satisfied, explain the reason and provide optional attractions instead of forcing an infeasible schedule.

**(5) Cross-Module Data Consistency**

When a user adds, deletes, or moves an attraction, the itinerary list, map markers, and route information must be updated consistently.

Mitigation: Use itinerary activity data as the single business data source and update related displays and validation results after itinerary changes.

**(6) Inaccurate or Outdated AI-Generated Content**

The large language model may generate nonexistent attractions or incorrect transportation suggestions, or it may present changed opening hours, ticket prices, or reservation requirements as established facts.

Mitigation: Calculate routes and times with business rules and map data rather than allowing the model to decide freely. Provide the model only with place data and validated schedules already available in the system; validate the returned structure and place names; display sources, update times, and verification notices for dynamic information; and require user confirmation before a generated proposal becomes the official version.

**(7) AI Service Cost, Latency, and Availability**

The external model service may involve usage costs, response latency, quota restrictions, or temporary unavailability.

Mitigation: Encapsulate a unified AI service interface, limit the context and output length of each request, track usage, and provide timeout and retry mechanisms. If the AI service is unavailable, the planning module can still generate a structured schedule from rules and map data, and users can continue to adjust and view existing plans manually.

### 8.2 Organizational Risks

**(1) Limited Development Time and Team Size**

A two-person team must complete requirements analysis, design, development, and testing, resulting in a substantial workload.

Mitigation: In the first version, automatically arrange only the attractions explicitly selected by the user rather than adding broad attraction discovery, hotel or flight booking, or complex global optimization. Prioritize the core loop of “enter attractions → generate itinerary → generate guide → confirm and adjust,” while deferring budgeting, payment, and other functions.

**(2) Scope Expansion**

The travel industry involves many different business areas. Adding hotel bookings, flight searches, or multi-user collaboration would significantly increase system complexity.

Mitigation: Define the project boundary clearly and keep personal travel planning as the sole core business area.

**(3) Module Integration and Collaboration**

Inconsistent frontend and backend interfaces or data structures may affect development progress.

Mitigation: Define APIs and core data models in advance and use version control and regular integration testing.

## 9. Professional Growth and Course Value

This project will help the team practice a complete software system analysis and design process.

In requirements analysis, the team must understand different travel habits and translate destinations, candidate attractions, and user preferences into computable time, order, and route constraints.

In system design, the team must establish relationships among users, attractions, travel plans, and itinerary activities and design interfaces and interaction processes between modules.

In software architecture, the team must address automatic itinerary generation, external map and AI service integration, data consistency, system maintenance, and extensibility.

In engineering practice, the team will improve its software development and project management abilities through agile development, code version management, collaborative development, system testing, and deployment.

The focus of this project is not to train complex algorithms but to use a real travel planning need to build a well-structured, complete, maintainable software system and to practice integrating a large language model service safely and controllably.

## 10. Conclusion

TripWise is a personalized travel planning and itinerary management platform for independent travelers.

The system uses Amap for place, distance, and transportation route information. TripWise then automatically generates a daily itinerary from the user's destination, dates, must-visit attractions, and preferences, and AI converts the validated schedule into a personalized travel guide.

The project's most important characteristic is its ability to **automatically generate an executable itinerary and guide from attractions selected by the user**. The system supports relaxed, intensive, in-depth, and balanced travel; automatically schedules attraction dates, visit order, activity times, transportation connections, and free-exploration periods; and allows users to lock, replace, or regenerate selected arrangements.

From a technical perspective, the project will use a frontend-backend separated and modular design. It will focus on constraint-driven itinerary generation, third-party map and AI service integration, time and route conflict detection, generated-content validation, version management, and cross-module data consistency.

Future extensions may include budget management, system-generated attraction recommendations, more complex global route optimization, multi-user collaboration, and public travel guide sharing.

The ultimate goal is to develop a **user-centered personal travel planning system that is functionally complete, clearly structured, maintainable, and extensible**.
