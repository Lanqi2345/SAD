# TripWise — An Intelligent Travel Itinerary Planning and Guide Generation System

**Team Name:** course project 5

**Team Members:** 钮兰淇 2451691  邓佳佳 2452867

## 1. Problem and Motivation

Independent travelers often need to switch between travel guide websites, maps, and note-taking tools and manually arrange attraction dates, visit order, duration, and transportation routes. This process is time-consuming, and replacing one attraction may require the entire itinerary to be adjusted again.

TripWise aims to solve this problem. Users only need to enter a destination, travel dates, desired attractions, and travel preferences, and the system automatically generates a day-by-day itinerary and travel guide.

The first version targets individual travelers visiting selected cities in mainland China. It does not provide flight, hotel, or ticket purchasing services. Budget management, multi-user collaboration, and public guide sharing are planned as future extensions.

## 2. Proposed Solution

### 2.1 Target Users

- **Tourists:** Enter travel requirements and generate, adjust, save, and view itineraries and guides.
- **Administrators:** Maintain supplementary attraction information, categories, tags, and information sources.

### 2.2 Core Functions

1. **Preference settings:** Users specify travel dates, daily start and end times, travel style, transportation preferences, and free-time requirements.
2. **Attraction selection:** Users search for and select must-visit and optional attractions.
3. **Automatic itinerary generation:** Based on the number of travel days, attraction locations, visit durations, and travel times, the system assigns attractions to each day and determines their order and estimated times.
4. **AI guide generation:** AI uses the generated itinerary to produce daily overviews, attraction descriptions, transportation tips, and important notes.
5. **Adjustment and regeneration:** Users can lock, replace, or move attractions and ask the system to create a more relaxed, more intensive, or less walking-intensive version.
6. **Maps and routes:** The system displays attractions on a map and checks distances, transportation times, and itinerary conflicts.
7. **Saving and version management:** Users confirm the final plan and can compare or restore previous versions.

### 2.3 Key Features

- Automatically generates a complete itinerary and guide from attractions selected by the user.
- Creates personalized arrangements based on relaxed, intensive, in-depth, or balanced travel styles.
- Uses business rules and map data to calculate time and routes, while AI primarily interprets requirements and generates guide text.
- Allows users to adjust automatically generated results and requires them to confirm the final plan.
- Displays sources or “verification required” notices for dynamic information such as opening hours, ticket prices, and reservation requirements.

### 2.4 Usability Goals

- First-time users can enter their requirements and generate a plan within 10 minutes.
- At least 80% of test users can independently complete generation, adjustment, and saving tasks.
- After entering a destination, dates, and attractions, users can obtain and save a complete plan within 3 minutes.
- Loading, success, failure, and timeout states provide clear feedback, and generation failures do not cause the loss of user input or existing versions.
- The target user satisfaction score for the core workflow is at least 4 out of 5.

## 3. Typical User Flow

1. The user creates a three-day trip to Shanghai and selects a relaxed travel style.
2. The user selects attractions such as the Bund, Shanghai Museum, and Wukang Road.
3. The system automatically creates a three-day itinerary based on attraction distances, visit durations, and transportation times.
4. AI generates a daily guide and important notes from the itinerary.
5. The user locks must-visit attractions and asks the system to regenerate part of the itinerary with a more intensive schedule or less walking.
6. The user checks map routes and information requiring verification, then confirms and saves the final plan.

## 4. Market Context and Innovation

Wanderlog provides itinerary planning, maps, and travel management; TripIt focuses on organizing reservation information; and Amap provides place search, routes, and navigation. These products demonstrate a mature demand for travel planning, although each product has a different focus.

TripWise's innovation is that the user selects the places they want to visit, while the system automatically organizes those places into an executable itinerary that matches the user's preferred pace and generates the corresponding guide. It is more personalized than a fixed guide and requires less time and effort than fully manual planning.

## 5. Technical Approach

- **Platform:** A frontend-backend separated web application supporting desktop and mobile browsers.
- **Frontend:** React, TypeScript, and Ant Design.
- **Backend:** Python and FastAPI.
- **Database:** PostgreSQL.
- **Map services:** Amap JavaScript API and Web Service API.
- **AI service:** A replaceable large language model interface.
- **Development tools:** GitHub, Docker, Pytest, Figma, and Draw.io or Mermaid.

The system uses business rules and map data to group attractions, determine their order, calculate transportation time, and detect conflicts. It then provides the validated structured itinerary to AI to generate guide text. This avoids relying entirely on AI to make route and timing decisions.

## 6. Team Organization and Plan

The team uses a lightweight Scrum approach, with each development stage lasting two weeks.

- **Member A:** Requirements analysis, frontend interfaces, interaction design, and usability testing.
- **Member B:** Backend, database, map and AI service integration, and itinerary generation logic.
- **Shared responsibilities:** System design, interface reviews, integration testing, and project documentation.

Preliminary schedule:

- **Weeks 1–2:** Requirements analysis, prototypes, and system design.
- **Weeks 3–4:** User, travel plan, and attraction search functions.
- **Weeks 5–6:** Automatic itinerary generation and AI guide prototype.
- **Weeks 7–8:** Map integration, plan adjustment, version management, and administration functions.
- **Weeks 9–10:** Integration testing, usability testing, optimization, and demonstration.

## 7. Expected Challenges

### 7.1 Technical Risks

- Attraction opening hours, ticket prices, and reservation information may be incomplete or outdated.
- Map or AI services may have costs, quotas, latency, or availability problems.
- When too many attractions are selected, the system may not be able to schedule all activities within the available time.
- AI may generate inaccurate content.

Mitigation measures include recording data sources and update times, encapsulating external service interfaces, validating itineraries with rules and map data, moving attractions that cannot be scheduled to an optional list, and requiring users to confirm the final plan.

### 7.2 Organizational Risks

The two-person team has limited time, and expanding the requirements may affect progress. Therefore, the first version only generates itineraries for attractions already selected by the user. It does not include broad automatic attraction recommendations, hotel or flight booking, or complex global optimization.

## 8. Professional Growth

This project helps the team practice requirements analysis, database design, frontend and backend development, third-party API integration, AI service integration, system testing, and agile collaboration. The team can also learn how to convert user preferences into business constraints and balance generation efficiency, result reliability, and user control.

## 9. Conclusion

The core TripWise workflow is:

**Enter destination, dates, and attractions → Automatically generate itinerary → Generate guide with AI → User adjusts and confirms → Save and use during the trip.**

The project aims to develop a simple, practical, adjustable, and extensible intelligent personal travel planning system.
