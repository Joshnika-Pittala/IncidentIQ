# IncidentIQ
### AI-Powered Incident Intelligence & Response Agent with Long-Term Memory

IncidentIQ is an AI-powered incident intelligence platform designed to help engineering and SRE teams investigate incidents, learn from historical failures, and improve future incident resolution.

Unlike traditional incident management systems, IncidentIQ uses **Hindsight long-term memory** to retain previous incident experiences, recall relevant knowledge, and provide context-aware troubleshooting recommendations through Groq AI.

## Problem Statement

Engineering and SRE teams frequently encounter recurring infrastructure failures and service outages.

However:
- Historical troubleshooting knowledge is often scattered or lost.
- Engineers repeatedly investigate similar incidents.
- Previous successful resolutions are not effectively reused.
- Lack of organizational memory increases incident resolution time.

IncidentIQ addresses these challenges by combining AI-powered analysis with persistent long-term memory.

## Our Solution

IncidentIQ acts as an intelligent incident response agent that:

1. Accepts and tracks infrastructure incidents.
2. Retrieves relevant historical incident experiences from Hindsight.
3. Uses Groq AI to analyze incidents with historical context.
4. Generates actionable troubleshooting and resolution recommendations.
5. Retains resolved incidents in long-term memory.
6. Uses previous experiences to improve future incident analysis.

## Key Features

### 1. Incident Dashboard
- Total, Open, Investigating, and Resolved incident statistics.
- Mean Time to Resolution (MTTR).
- Incident analytics and visualizations.
- Recent incident activity.

### 2. Incident Management
- Create and manage incidents.
- Assign severity and categories.
- Track affected services.
- Search and filter incidents.
- Maintain incident timelines.

### 3. AI-Powered Incident Analysis
- Groq API integration.
- Root cause analysis.
- Probable causes and confidence levels.
- Risk and impact assessment.
- Actionable troubleshooting steps.
- Recommended resolutions.
- Preventive measures.
- Historical context injection.

### 4. Hindsight Long-Term Memory
Hindsight is the primary long-term memory layer.

- Retains resolved incident experiences.
- Recalls similar historical incidents.
- Stores root causes, resolutions, and preventive actions.
- Provides relevant memories to the AI analyzer.
- Supports learning from previous incident outcomes.

SQLite TF-IDF similarity search provides a fallback when Hindsight is unavailable.

### 5. Resolution Center
- Record incident root causes.
- Document resolution steps.
- Add preventive actions.
- Move incidents into resolved history.
- Automatically retain resolved incident knowledge in Hindsight.

### 6. Operator Feedback
- Helpful and Not Helpful feedback.
- Tracks resolution effectiveness.
- Uses operator feedback to improve historical resolution ranking.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application logic |
| Streamlit | User interface |
| SQLite | Local incident database |
| Groq API | AI-powered incident analysis |
| GPT-OSS-120B | Language model |
| Hindsight Cloud | Persistent long-term memory |
| hindsight-client | Hindsight integration |
| scikit-learn | TF-IDF similarity fallback |
| Pandas | Data processing |
| Plotly | Interactive visualizations |

## System Architecture

```text
             User / SRE Engineer
                     |
                     v
             IncidentIQ Dashboard
                     |
                     v
              Incident Manager
                     |
                     v
              AI Analyzer
                     |
              +------+------+
              |             |
              v             v
        Hindsight Cloud   SQLite
        Long-Term Memory  Fallback
              |             |
              +------+------+
                     |
                     v
                Groq API
             (GPT-OSS-120B)
                     |
                     v
           Context-Aware Analysis
                     |
                     v
             Resolution Center
                     |
                     v
             Incident Resolution
                     |
                     v
           Retain Experience in
             Hindsight Memory
                     |
                     v
             Future Learning
```

## Hindsight Integration

Hindsight enables IncidentIQ to learn from previous incident experiences.

### Retain
When an incident is resolved, IncidentIQ retains relevant information, including:
- Incident description.
- Root cause.
- Resolution steps.
- Preventive actions.
- Resolution outcome.

### Recall
When a new incident is analyzed:
- IncidentIQ queries the Hindsight memory bank.
- Relevant historical experiences are retrieved.
- Similar incident information is included in the AI prompt.

### Learn
The AI analyzer uses retrieved historical knowledge to generate more context-aware recommendations.

This creates a continuous learning cycle:

**Incident → Resolution → Retention → Recall → Improved Analysis**

Hindsight Cloud is the primary memory backend, with SQLite TF-IDF fallback functionality.

## Installation and Setup

### Prerequisites
- Python 3.10 or later.
- Internet connection.
- Groq API key.
- Hindsight Cloud account and API key.

### Step 1: Clone the repository

```powershell
git clone https://github.com/Joshnika-Pittala/IncidentIQ.git
```

### Step 2: Create a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Step 3: Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### Step 4: Configure environment variables

Create a `.env` file using `.env.example` as a template.

Configure:

```env
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b

HINDSIGHT_API_URL=https://api.hindsight.ai
HINDSIGHT_API_KEY=your_hindsight_api_key
HINDSIGHT_BANK_ID=incidentiq
```

Never commit `.env` or expose API keys publicly.

### Step 5: Run the application

```powershell
python -m streamlit run app.py
```

Open:

```text
http://localhost:8501
```

## Environment Variables

| Variable | Description |
|---|---|
| GROQ_API_KEY | Groq authentication key |
| GROQ_MODEL | Groq language model |
| HINDSIGHT_API_URL | Hindsight API endpoint |
| HINDSIGHT_API_KEY | Hindsight authentication key |
| HINDSIGHT_BANK_ID | Hindsight memory bank identifier |
| DATABASE_PATH | Optional SQLite database location |

## Demo Workflow

Judges can explore IncidentIQ through the following workflow:

1. Open the IncidentIQ dashboard.
2. Select an existing incident or create a new one.
3. Navigate to AI Analyzer.
4. Run AI-powered incident analysis.
5. Inspect historical memories retrieved from Hindsight.
6. Review the recommended root causes and troubleshooting steps.
7. Navigate to Resolution Center.
8. Record the root cause and resolution notes.
9. Resolve the incident.
10. Verify that the incident experience is retained in Hindsight.
11. Analyze another incident and observe how historical knowledge is reused.

## Testing

The project includes automated tests covering:
- Incident database operations.
- Memory retention and retrieval.
- Hindsight integration.
- SQLite fallback.
- API error handling.
- Memory enrichment.

The implementation previously passed **14 automated tests**. Run the following command to verify the current version:

```powershell
pytest -v
```

## Project Structure

```text
IncidentIQ/
│
├── app.py
├── config.py
├── database.py
├── memory_engine.py
├── ai_analyzer.py
├── sample_data.py
├── ui_styles.py
│
├── tests/
│   └── test_incidentiq.py
│
├── data/
│   └── incidentiq.db
│
├── .streamlit/
│   └── config.toml
│
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## Future Improvements

- Integration with monitoring and observability platforms.
- Automated incident detection.
- Real-time alert ingestion.
- Advanced incident correlation.
- Multi-agent incident investigation.
- Improved feedback-driven resolution ranking.
- Deployment for production SRE environments.

## Project Vision

IncidentIQ aims to move incident management beyond simply recording failures.

By combining AI reasoning with persistent organizational memory, it enables engineering teams to remember previous experiences, reuse successful resolutions, and continuously improve incident response.