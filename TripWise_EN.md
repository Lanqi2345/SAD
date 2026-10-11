# TripWise — A Personalized Travel Itinerary Planning and Management System

**Team Name:** course project 5
**Team Members:**  钮兰淇2451691  邓佳佳 2452867

## 1. Background and Motivation

### 1.1 Project Background

As independent travel becomes increasingly popular, more travelers want to create personalized travel plans based on their interests, available time, and travel habits.

At present, travelers usually need to use multiple platforms to plan a trip. For example, they may use travel guide websites to learn about attractions, map applications to check locations and transportation routes, and notes, calendars, or spreadsheets to organize daily itineraries.

This approach causes problems such as fragmented information, cumbersome operations, and inconvenient itinerary adjustments.

In addition, traditional travel guides usually provide relatively fixed recommended routes, making it difficult to accommodate different preferences for travel pace. Some travelers want to visit more attractions within a limited time, while others prefer a slower pace with sufficient time for rest and free exploration.

Therefore, we plan to develop TripWise, a travel planning and itinerary management system centered on individual travel preferences.

### 1.2 Problems to Be Addressed

1. **Fragmented travel information:** Travelers need to switch between multiple platforms to find attraction locations, descriptions, and transportation information.
2. **Lack of personalization:** Fixed travel guides cannot easily adapt to different travel interests and preferred travel paces.
3. **Cumbersome itinerary management:** Travelers must manually organize daily attractions, activity order, transportation, and visit duration.
4. **Inconvenient itinerary adjustment:** After changing one attraction, travelers may need to recheck the day's activities and transportation routes.
5. **Lack of flexible arrangements:** Traditional detailed schedules may not suit travelers who want to explore a city freely.

### 1.3 Project Objectives

This project aims to build a software platform that integrates travel location search, supplementary travel information, personal preference management, itinerary planning, AI-assisted guide generation, and map-based route display.

The system is intended to help travelers create plans that match their personal habits more easily while making changes and adjustments more convenient throughout the trip.

**Core project concept: The travel plan should adapt to the traveler rather than forcing the traveler to adapt to a fixed itinerary.**

## 2. Target Users and Scope

### 2.1 Target Users

The system defines two primary user roles.

**(1) Tourist**

- Register, sign in, and manage personal information.
- Set travel interests and travel styles.
- Search for destinations and attractions.
- Save favorite places.
- Create and manage personal travel plans.
- Edit daily itineraries and free-time periods.
- View maps, routes, and travel times.
- Use AI to generate personalized travel guide drafts based on travel preferences and existing itineraries.
- Review, edit, regenerate, and save AI-generated guides.
- Save and modify travel plans.

**(2) Administrator**

- Manage platform users.
- Maintain supplementary attraction information created by the platform.
- Manage attraction categories and travel tags.
- Review or update travel information.
- Handle error reports submitted by users.
- View basic operational information.

### 2.2 Project Scope

TripWise is initially positioned as a personal travel planning and management platform. Its main focus is travel information integration, personal travel preferences, daily itinerary organization, AI-assisted guide generation, and map-based route display.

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

#### 3.1.4 Personalized Itinerary Management

Users can arrange attractions and activities by travel date and adjust visit times and activity order according to their needs.

The system divides daily activities into three categories:

**Fixed Activity:** An activity with a confirmed start time that should not be adjusted casually, such as a reserved museum visit.

**Flexible Activity:** An activity whose time or order can be changed according to the day's circumstances, such as exploring a neighborhood.

**Free Time:** Time deliberately reserved for rest, free exploration, or activities decided at short notice.

The system primarily supports:

- Adding and deleting activities by date.
- Setting activity times and estimated durations.
- Adjusting the order of daily activities.
- Moving attractions between dates.
- Reserving free-time and rest periods.
- Checking for time overlaps between activities.
- Warning users when an itinerary may be too intensive for their selected travel style.
- Saving and modifying travel arrangements at any time.

For example, a relaxed traveler may schedule only two major attractions per day and reserve half a day for free activities. An intensive traveler may schedule more attractions, while the system provides necessary reminders based on transportation time.

The system does not force users to follow a fixed itinerary template and preserves sufficient freedom for manual adjustment.

#### 3.1.5 AI-Assisted Travel Guide Generation

The system allows users to generate personalized travel guide drafts with AI based on the destination, travel dates, personal preferences, saved places, and planned daily itinerary.

The main functions include:

- Selecting either the entire travel plan or a single day as the generation scope.
- Generating a structured guide based on travel style, interest tags, activity order, and free time.
- Generating daily overviews, attraction descriptions, visit tips, transportation connection suggestions, and important notes.
- Supporting additional instructions such as “more relaxed,” “more intensive,” “add food recommendations,” or “emphasize cultural experiences.”
- Supporting partial rewriting, full regeneration, and manual editing.
- Saving generated versions and associating user-confirmed content with the relevant travel plan.
- Marking time-sensitive information, such as opening hours, ticket prices, and reservation policies, as “verification required” and displaying available data sources and update times.

AI-generated results are treated as editable supporting drafts. The system organizes user preferences, itinerary data, and place and transportation information returned by the map service into structured context, which is then provided to a large language model to generate natural-language content. The AI must not invent attractions, routes, or real-time policies. Information that cannot be confirmed by reliable data must be presented with an appropriate notice. Users may accept, edit, or discard the generated result, and the original itinerary is never overwritten automatically.

The guide generation process is as follows:

1. The user selects a travel plan, generation scope, and additional requirements.
2. The system reads user preferences, daily activities, place information, and route data, then checks whether the required information is complete.
3. The backend assembles verified data into structured context and calls the AI service to generate a guide draft.
4. The system validates the returned structure, attraction names, and date range, and adds verification notices to time-sensitive information.
5. The user previews the result and may partially rewrite, fully regenerate, or directly edit it.
6. After confirmation, the user saves the guide version. If the original itinerary changes later, the system indicates that the guide may need to be regenerated.

#### 3.1.6 Map and Route Management

The system uses the geographic information capabilities provided by Amap to help users inspect and manage itineraries.

The main functions include:

- Marking itinerary attractions on a map.
- Displaying attraction locations by date.
- Querying transportation routes between attractions.
- Retrieving estimated distances and travel times.
- Reminding users to adjust itineraries based on transportation time.
- Allowing users to return from the map view to the itinerary editing interface.

For example, if a user schedules two distant attractions in consecutive time slots, the system can use the travel time returned by the map service to warn that the available transition time may be insufficient.

The map service only provides relevant geographic and transportation data. The decision to adjust the plan remains with the user.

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

1. **Travel-style-driven personalization:** The system converts relaxed, intensive, in-depth, and balanced travel styles into specific preferences such as daily attraction count, activity duration, transportation tolerance, and free time.
2. **Coexistence of fixed, flexible, and free activities:** Users can distinguish between reservations that should not be changed casually, ordinary activities whose order may be adjusted, and periods for rest or free exploration, making itineraries both clear and flexible.
3. **AI-assisted generation of editable guides:** AI creates guide drafts from user preferences, actual itineraries, place information, and route data. It supports partial rewriting, full regeneration, and manual editing without changing the official itinerary on its own.
4. **Map and itinerary integration:** The system displays daily attractions on a map, uses a third-party map service to check distances and travel times, and warns about time conflicts or unreasonable consecutive arrangements.
5. **Verifiable information and user control:** Dynamic information such as opening hours, ticket prices, and reservation requirements includes sources, update times, or verification notices. All AI-generated content is saved only after user confirmation.
6. **End-to-end trip management:** The system supports an integrated workflow from creating a trip, searching for and saving locations, and organizing an itinerary to generating a guide and viewing or adjusting the plan during travel.

### 3.3 Usability Goals

The primary usability goals are learnability, ease of operation, clear feedback, and error recovery. The following metrics will be used for evaluation:

- **Learnability:** A first-time user without training should be able to complete the basic process of creating a three-day trip, setting preferences, adding attractions, and saving the itinerary within 10 minutes.
- **Task success rate:** At least 80% of test users should independently complete core tasks such as creating a trip, editing a daily itinerary, generating an AI guide, and saving the result.
- **Operational efficiency:** A user should be able to generate and save an AI guide draft from an existing travel plan within 3 minutes. Common operations for adding, moving, and deleting activities should require no more than three primary clicks or drag actions.
- **Visibility of system status:** Map queries, route calculations, and AI generation should display clear loading states. After an operation succeeds, fails, or times out, the system should promptly show the result and suggested next step.
- **Error prevention and recovery:** Important actions such as deleting an itinerary or overwriting a guide require confirmation. Edited content supports cancellation or recovery, and an AI generation failure must not cause the loss of an existing itinerary or manually edited content.
- **Interface consistency and readability:** Pages use consistent date, activity type, button, and status indicators. Core text remains clearly readable in both desktop and mobile browsers.
- **User satisfaction:** After usability testing, the target average satisfaction score for the core workflow is at least 4 out of 5. Low-scoring tasks will be recorded as input for later iterations.

## 4. Typical User Scenario

Suppose a traveler plans a three-day trip to Shanghai and wants to explore the city at a relatively relaxed pace.

**Step 1: Create a Trip**

The user enters “Shanghai” as the destination, sets the travel dates, and selects “Relaxed Travel.”

**Step 2: Set Preferences**

The user wants to visit approximately two major attractions per day and preserve sufficient time for free exploration.

**Step 3: Search for Attractions**

The user searches TripWise for places such as the Bund and Wukang Road. The system calls the Amap API to retrieve candidate places and geographic locations and displays supplementary information maintained by the platform.

**Step 4: Create the Itinerary**

The user adds interesting places to the daily itinerary, sets estimated times for each activity, and reserves free-time periods.

**Step 5: Generate a Guide with AI Assistance**

The user selects “Generate Guide.” Based on the relaxed-travel preference, saved places, and three-day itinerary, the system generates a guide draft containing daily themes, attraction descriptions, transportation connection suggestions, and free-exploration tips. The user can ask the AI to add local food content or rewrite only one day of the guide.

**Step 6: Check the Itinerary and Guide**

Based on activity times and estimated transportation times from the map service, the system warns the user about possible time conflicts or an overly intensive itinerary.

For dynamic information such as opening hours, ticket prices, or reservation requirements, the system asks the user to verify the information through the listed sources. The user can edit the AI draft directly, and unconfirmed content does not overwrite the original itinerary.

**Step 7: Adjust and Save**

The user adjusts attraction order and activity times based on the suggestions and then saves the travel plan.

**Step 8: Use During the Trip**

During the trip, the user can view the current day's itinerary, make temporary adjustments, or use Amap for navigation.

This scenario represents the complete core workflow of TripWise:

**Create trip → Set preferences → Search for attractions → Create itinerary → Generate an AI guide draft → Check and adjust → Save and use.**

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

**4. User-Controlled Planning**

The system provides information and suggestions but does not force users to accept automatically generated itineraries, emphasizing user control over travel arrangements.

**5. AI-Assisted Generation of Editable Guides**

AI converts user preferences, actual itineraries, and map data into readable personalized guides and supports partial rewriting and manual editing. Its role is to reduce the effort required to organize and express information rather than make travel decisions for the user or present uncertain information as fact.

## 6. Preliminary Technical Approach

### 6.1 Platform and Technology Selection

The project plans to use a frontend-backend separated web application architecture.

**Frontend:**

- React + TypeScript.
- Ant Design or another mature UI component library.
- Responsive layout supporting desktop and mobile browsers.

**Backend:**

- Python + FastAPI.
- User management, travel management, itinerary management, and business rules.

**Database:**

- PostgreSQL.
- Storage of users, travel preferences, travel plans, daily activities, and supplementary attraction information created by the platform.

**External Map Services:**

- Amap JavaScript API.
- Amap Web Service API.
- Primarily used for map display, place search, and route queries.

**AI Services:**

- A replaceable large language model service interface for generating travel guide text.
- Structured prompts containing user preferences, itineraries, and verified place information.
- A fixed JSON output structure, with the backend responsible for format validation, sensitive-information filtering, and result version management.

**Development and Deployment:**

- Git + GitHub.
- Docker.
- Testing tools such as Pytest.

### 6.2 System Design Approach

The system uses a modular monolithic architecture. User management, travel content management, travel management, itinerary management, AI guide generation, and map service integration are divided into independent business modules.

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
- Daily itinerary editing.
- Fixed, flexible, and free-time activity management.
- Time conflict detection.
- Itinerary density and travel-style reminders.
- Preparing structured context for the AI.
- Validating, saving, and versioning AI-generated guide drafts.

This division reduces duplicate development and highlights the value of TripWise's own business system.

**The AI service is responsible for:**

- Generating guide drafts from structured context supplied by TripWise.
- Rewriting a specified date or section according to user instructions.
- Returning structured content without directly modifying official itineraries or third-party place data.

## 7. Team Organization and Project Plan

### 7.1 Team Organization

The project is planned for a two-person team.

**Member A:**

- User requirements analysis.
- Frontend interface and interaction design.
- Travel preference settings and itinerary editing interfaces.
- AI guide generation, comparison, and editing interfaces.
- Interface testing and user experience improvement.

**Member B:**

- Backend business logic development.
- Database and API design.
- Amap service integration.
- AI service abstraction, prompt templates, and result validation.
- Itinerary conflict detection and data management.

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

**Weeks 5–6: Core Itinerary Management and AI Guide Prototype**

Implement travel style settings, daily itinerary editing, activity classification, and time conflict detection. Complete the structured prompts, guide generation interface, and editable draft prototype.

**Weeks 7–8: Map Integration, AI Improvements, and Administration**

Implement Amap integration, route queries, itinerary-map synchronization, and a basic administrator interface. Improve partial rewriting, generation version management, exception handling, and information-verification notices.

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

Mitigation: Use business rules to detect activity overlaps and provide warnings based on the estimated time returned by the map route service.

**(5) Cross-Module Data Consistency**

When a user adds, deletes, or moves an attraction, the itinerary list, map markers, and route information must be updated consistently.

Mitigation: Use itinerary activity data as the single business data source and update related displays and validation results after itinerary changes.

**(6) Inaccurate or Outdated AI-Generated Content**

The large language model may generate nonexistent attractions or incorrect transportation suggestions, or it may present changed opening hours, ticket prices, or reservation requirements as established facts.

Mitigation: Provide the model only with place and itinerary data already available in the system; validate the structure and place names returned; display sources, update times, and verification notices for dynamic information; and treat generated content as a draft that must be confirmed by the user before it is saved.

**(7) AI Service Cost, Latency, and Availability**

The external model service may involve usage costs, response latency, quota restrictions, or temporary unavailability.

Mitigation: Encapsulate a unified AI service interface, limit the context and output length of each request, track usage, and provide timeout and retry mechanisms. If the AI service is unavailable, the system will retain complete manual itinerary editing and text-based viewing capabilities.

### 8.2 Organizational Risks

**(1) Limited Development Time and Team Size**

A two-person team must complete requirements analysis, design, development, and testing, resulting in a substantial workload.

Mitigation: Prioritize the core travel planning workflow and limit the AI scope to “generating an editable guide draft from an existing itinerary.” Fully automated planning will not be implemented in the first version, while features such as budgeting and payment will be deferred to future extensions.

**(2) Scope Expansion**

The travel industry involves many different business areas. Adding hotel bookings, flight searches, or multi-user collaboration would significantly increase system complexity.

Mitigation: Define the project boundary clearly and keep personal travel planning as the sole core business area.

**(3) Module Integration and Collaboration**

Inconsistent frontend and backend interfaces or data structures may affect development progress.

Mitigation: Define APIs and core data models in advance and use version control and regular integration testing.

## 9. Professional Growth and Course Value

This project will help the team practice a complete software system analysis and design process.

In requirements analysis, the team must understand different travel habits and translate user preferences into specific system functions and business rules.

In system design, the team must establish relationships among users, attractions, travel plans, and itinerary activities and design interfaces and interaction processes between modules.

In software architecture, the team must address external map service integration, data consistency, system maintenance, and extensibility.

In engineering practice, the team will improve its software development and project management abilities through agile development, code version management, collaborative development, system testing, and deployment.

The focus of this project is not to train complex algorithms but to use a real travel planning need to build a well-structured, complete, maintainable software system and to practice integrating a large language model service safely and controllably.

## 10. Conclusion

TripWise is a personalized travel planning and itinerary management platform for independent travelers.

The system uses Amap for place search, geolocation, and transportation route information, while TripWise itself manages supplementary travel content, personal travel preferences, travel plans, daily itineraries, and AI guide drafts.

The project's most important characteristic is its **flexible itinerary planning mechanism centered on the user's travel style**. The system supports relaxed travel, intensive travel, in-depth travel, and balanced travel and allows users to arrange fixed activities, flexible activities, and free-exploration time according to their personal habits.

From a technical perspective, the project will use a frontend-backend separated and modular design. It will focus on travel data management, third-party map and AI service integration, itinerary time-conflict detection, generated-content validation, and cross-module data consistency.

Future extensions may include budget management, AI-based automatic itinerary planning, multi-user collaboration, and public travel guide sharing.

The ultimate goal is to develop a **user-centered personal travel planning system that is functionally complete, clearly structured, maintainable, and extensible**.
