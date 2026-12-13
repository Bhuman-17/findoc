# FinDoc documentation

Start with the [project README](../README.md). The documents below are numbered in reading order.

| # | Document | What it covers |
|---|---|---|
| 01 | [System blueprint](01_System_Blueprint.md) | Problem, users, use cases, scope, the original SLO plan |
| 02 | [Architecture](02_Architecture.md) | Layers, request flow, data stores; diagrams in [architecture/](architecture/) ([high level](architecture/02_High_Level_Architecture.png), [detailed](architecture/02b_Detailed_Architecture.png), [interactive](architecture/02b_Detailed_Architecture.html)) |
| 03 | [Architecture decision records](03_ADR.md) | Why LangGraph, hybrid retrieval, governed skills, forced RLS, Docker on Render, the MCP gateway, and more |
| 04 | [Detailed solution design](04_Detailed_Solution_Design.md) | SLO definitions, routing, agents, data model, evaluation design |
| 05 | [Agents and skills](05_Agents_and_Skills.md) | The 13 agents and 22 governed skills, generated from the registries |
| 06 | [SLO report](06_SLO_Report.md) | All 19 SLOs: target, measured value, met or missed; the capstone SLO sheet |
| 07 | [Evaluation and Langfuse](07_Evaluation_and_Langfuse.md) | Datasets, judges, experiments; the [Langfuse guide](07_Evaluation_and_Langfuse.md#langfuse-guide) |
| 08 | [Security review](08_Security_Review.md) | Auth0 roles, row-level security, guardrails, secrets |
| 09 | [Deployment and operations](09_Deployment_and_Operations.md) | Render, Vercel, Neon, Upstash, R2, Auth0, Langfuse; run book |
| 10 | [Code map](10_Code_Map.md) | Exact files, functions and line numbers for each area |
| 11 | [Known limitations and roadmap](11_Known_Limitations_and_Roadmap.md) | What is not done yet, and the plan |
| 12 | [Release notes](12_Release_Notes.md) | v1.0 → v1.1 → v1.2 → v1.3 → v1.4 → v1.4.1 |
| 13 | [Demo script](13_Demo_Script.md) | Step-by-step live demo with expected answers |
| 14 | [Mentor Q&A](14_Mentor_QA.md) | Answers to the mentor's review questions |
| 15 | [Integration setup](15_Integration_Setup.md) | How to get each API key for `.env` |
| 16 | [LangGraph guide](16_LangGraph_Guide.md) | The chat and Investment Board graphs |

## Other material

| Folder | Contents |
|---|---|
| [presentation/](presentation/FinDoc_Capstone_Presentation.pptx) | Capstone presentation (PowerPoint) |
| [media/](media/) | Logo, tech-stack image, [1-minute demo video](media/demo/FinDoc_Demo.mp4), [screenshots](media/screenshots/) |
| [reports/](reports/) | Dated reports: [live verification 20 Nov](reports/08_Live_Verification_20Nov.md), [audit and final report 20 Nov](reports/09_Audit_and_Final_Report_20Nov.md), [Render start-up incident 20 Nov](reports/10_Incident_Render_Startup_20Nov.md), [bug log](reports/BUG_LOG.md) |
| [sql/](sql/) | SQL the owner runs on Neon: [schema + forced RLS](sql/neon_setup.sql), [admin totals](sql/neon_admin_totals.sql), [chat checkpoints](sql/v11_chat_checkpoints.sql), [review queue](sql/v12_review_queue.sql) |
| [design/mobile_v2/](design/mobile_v2/) | Mobile v2 design source (12 screens, `.dc.html`) |
| [design/mobile_v3/](design/mobile_v3/) | Mobile v3 design source (14 artboards incl. the boot animation) |
| [design/mobile_v3_1/](design/mobile_v3_1/) | Mobile v3.1 simple design (current phone layout, 15 artboards incl. light Ask) |
| [tracker/](tracker/FinalProgressTracker.xlsx) | Capstone progress tracker (Excel) |
| [../samples/](../samples/README.md) | Fictional reports, portfolios and a chart to test with |
