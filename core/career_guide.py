"""Career roadmaps, skill progress helpers, and interview/resume prompt builders (Phase 6)."""

from __future__ import annotations

from dataclasses import dataclass

from memory.database import CareerSkillRecord

TRACK_NAMES: tuple[str, ...] = (
    "AI / ML Engineer",
    "Data Science & Analytics",
    "Software Developer (Java & Python)",
    "Full-Stack Web Developer",
)

DEFAULT_CAREER_SKILLS: list[dict[str, object]] = [
    # AI / ML Engineer (seeded thoughtfully for Leela's Java + Python + basic AI starting point)
    {
        "track": "AI / ML Engineer",
        "skill_name": "Python for AI (functions, OOP, files)",
        "stage": "Foundations",
        "est_weeks": 2,
        "resource_hint": "Official Python Tutorial & Practice Exercises",
        "mini_project": "CLI Flashcard Quiz App in Python",
        "status": "Learning",
    },
    {
        "track": "AI / ML Engineer",
        "skill_name": "Math Essentials (Linear Algebra, Probability, Calculus basics)",
        "stage": "Foundations",
        "est_weeks": 3,
        "resource_hint": "Khan Academy / 3Blue1Brown Essence of Linear Algebra",
        "mini_project": "Matrix Operations Calculator without libraries",
        "status": "Not Started",
    },
    {
        "track": "AI / ML Engineer",
        "skill_name": "NumPy & Pandas Data Handling",
        "stage": "Core",
        "est_weeks": 2,
        "resource_hint": "NumPy & Pandas official user guides, Kaggle Learn",
        "mini_project": "College Marks Analyzer from CSV",
        "status": "Not Started",
    },
    {
        "track": "AI / ML Engineer",
        "skill_name": "Machine Learning Core (scikit-learn)",
        "stage": "Core",
        "est_weeks": 4,
        "resource_hint": "Kaggle Intro to ML, scikit-learn documentation",
        "mini_project": "Student Score & House Price Predictor",
        "status": "Not Started",
    },
    {
        "track": "AI / ML Engineer",
        "skill_name": "Deep Learning & Neural Networks (PyTorch basics)",
        "stage": "Intermediate",
        "est_weeks": 4,
        "resource_hint": "PyTorch Beginner Tutorials, fast.ai",
        "mini_project": "Handwritten Digit Recognizer (MNIST)",
        "status": "Not Started",
    },
    {
        "track": "AI / ML Engineer",
        "skill_name": "Generative AI, Prompting & LLM APIs",
        "stage": "Intermediate",
        "est_weeks": 3,
        "resource_hint": "OpenAI / Google Gemini official docs & DeepLearning.AI short courses",
        "mini_project": "Notes Summarizer & Quiz Generator",
        "status": "Learning",
    },
    {
        "track": "AI / ML Engineer",
        "skill_name": "Git, GitHub & Portfolio Deployment",
        "stage": "Projects",
        "est_weeks": 2,
        "resource_hint": "Git official docs & GitHub Skills",
        "mini_project": "Published GitHub AI Portfolio with README demos",
        "status": "Not Started",
    },
    # Data Science & Analytics
    {
        "track": "Data Science & Analytics",
        "skill_name": "SQL Queries, Joins & Aggregations",
        "stage": "Foundations",
        "est_weeks": 2,
        "resource_hint": "SQLBolt / Mode SQL Tutorial",
        "mini_project": "College Library SQL Database Queries",
        "status": "Not Started",
    },
    {
        "track": "Data Science & Analytics",
        "skill_name": "Python Data Cleaning (Pandas)",
        "stage": "Core",
        "est_weeks": 2,
        "resource_hint": "Kaggle Pandas micro-course",
        "mini_project": "Clean & summarize a messy CSV dataset",
        "status": "Not Started",
    },
    {
        "track": "Data Science & Analytics",
        "skill_name": "Data Visualization (Matplotlib & Seaborn)",
        "stage": "Core",
        "est_weeks": 2,
        "resource_hint": "Matplotlib & Seaborn official galleries",
        "mini_project": "Semester Performance Visual Dashboard",
        "status": "Not Started",
    },
    {
        "track": "Data Science & Analytics",
        "skill_name": "Statistics & Hypothesis Testing",
        "stage": "Intermediate",
        "est_weeks": 3,
        "resource_hint": "Khan Academy Statistics & StatQuest",
        "mini_project": "A/B Test Analysis Report",
        "status": "Not Started",
    },
    {
        "track": "Data Science & Analytics",
        "skill_name": "End-to-End Case Study & Storytelling",
        "stage": "Projects",
        "est_weeks": 3,
        "resource_hint": "Kaggle Notebooks & public datasets",
        "mini_project": "Portfolio Data Story with Charts & Conclusions",
        "status": "Not Started",
    },
    # Software Developer (Java & Python)
    {
        "track": "Software Developer (Java & Python)",
        "skill_name": "Java OOP & Collections Mastery",
        "stage": "Foundations",
        "est_weeks": 3,
        "resource_hint": "Oracle Java Tutorials & college lab exercises",
        "mini_project": "Student Management System in Java",
        "status": "Learning",
    },
    {
        "track": "Software Developer (Java & Python)",
        "skill_name": "Data Structures & Algorithms (Arrays, Trees, Graphs, DP)",
        "stage": "Core",
        "est_weeks": 8,
        "resource_hint": "NeetCode / Striver DSA sheet / GeeksforGeeks",
        "mini_project": "Solve & document 100 core DSA problems",
        "status": "Not Started",
    },
    {
        "track": "Software Developer (Java & Python)",
        "skill_name": "Databases (SQL & SQLite / PostgreSQL)",
        "stage": "Core",
        "est_weeks": 2,
        "resource_hint": "SQLBolt & official SQLite docs",
        "mini_project": "Expense Tracker backed by SQLite",
        "status": "Not Started",
    },
    {
        "track": "Software Developer (Java & Python)",
        "skill_name": "Testing, Debugging & Clean Code",
        "stage": "Intermediate",
        "est_weeks": 2,
        "resource_hint": "pytest & JUnit official guides",
        "mini_project": "Unit-tested Java & Python mini-library",
        "status": "Not Started",
    },
    {
        "track": "Software Developer (Java & Python)",
        "skill_name": "REST APIs & Backend Basics (FastAPI / Spring Boot)",
        "stage": "Projects",
        "est_weeks": 4,
        "resource_hint": "FastAPI official tutorial / Spring Guides",
        "mini_project": "Student Task API with docs & tests",
        "status": "Not Started",
    },
    # Full-Stack Web Developer
    {
        "track": "Full-Stack Web Developer",
        "skill_name": "HTML, CSS & Responsive Layouts",
        "stage": "Foundations",
        "est_weeks": 2,
        "resource_hint": "MDN Web Docs & freeCodeCamp",
        "mini_project": "Personal Engineering Portfolio Website",
        "status": "Not Started",
    },
    {
        "track": "Full-Stack Web Developer",
        "skill_name": "JavaScript Fundamentals & DOM",
        "stage": "Core",
        "est_weeks": 3,
        "resource_hint": "javascript.info & MDN",
        "mini_project": "Interactive Study Timer & To-Do Web App",
        "status": "Not Started",
    },
    {
        "track": "Full-Stack Web Developer",
        "skill_name": "Frontend Framework (React basics)",
        "stage": "Intermediate",
        "est_weeks": 4,
        "resource_hint": "Official React Learn docs",
        "mini_project": "AI Notes Search UI",
        "status": "Not Started",
    },
    {
        "track": "Full-Stack Web Developer",
        "skill_name": "Backend API + Database Integration",
        "stage": "Projects",
        "est_weeks": 4,
        "resource_hint": "FastAPI / Node.js official docs",
        "mini_project": "Full-Stack College Assignment Tracker",
        "status": "Not Started",
    },
]


@dataclass(frozen=True)
class TrackProgress:
    """Progress summary for a career roadmap."""

    confident: int
    learning: int
    not_started: int
    total: int
    percent: int


def calculate_track_progress(skills: list[CareerSkillRecord]) -> TrackProgress:
    """Compute weighted mastery percentage (Confident=100%, Learning=40%, Not Started=0%)."""
    total = len(skills)
    if total == 0:
        return TrackProgress(0, 0, 0, 0, 0)
    confident = sum(1 for s in skills if s.status == "Confident")
    learning = sum(1 for s in skills if s.status == "Learning")
    not_started = total - confident - learning
    score = (confident * 1.0 + learning * 0.4) / total
    return TrackProgress(
        confident=confident,
        learning=learning,
        not_started=not_started,
        total=total,
        percent=int(round(score * 100)),
    )


def _format_skill_summary(skills: list[CareerSkillRecord]) -> str:
    return "\n".join(f"- {s.skill_name} [{s.stage}]: {s.status}" for s in skills)


def build_skill_gap_prompt(track: str, skills: list[CareerSkillRecord]) -> str:
    return (
        f"Analyze my skill gaps for the '{track}' path based on my current progress:\n"
        f"{_format_skill_summary(skills)}\n\n"
        f"Tell me the top 3 skills to focus on next, why they matter, and one small project to build first."
    )


def build_roadmap_ai_prompt(track: str, skills: list[CareerSkillRecord]) -> str:
    return (
        f"/plan create a realistic semester-friendly roadmap for '{track}' starting from my current status:\n"
        f"{_format_skill_summary(skills)}\n\n"
        f"Give weekly goals, well-known free resources (don't invent URLs), and portfolio mini-projects."
    )


def build_mock_interview_prompt(
    track: str, level: str, skills: list[CareerSkillRecord]
) -> str:
    active = [s.skill_name for s in skills if s.status in ("Confident", "Learning")]
    focus = ", ".join(active[:4]) if active else f"basics of {track}"
    return (
        f"Act as a friendly, realistic interviewer for a '{level}' interview in '{track}'. "
        f"Focus first on: {focus}. Ask me ONE question at a time, wait for my answer, "
        f"give kind honest feedback, and keep track of my score."
    )


def build_resume_tip_prompt(track: str, skills: list[CareerSkillRecord]) -> str:
    earned = [s for s in skills if s.status in ("Confident", "Learning")]
    listed = (
        "\n".join(f"- {s.skill_name} ({s.status}) | Project idea: {s.mini_project}" for s in earned)
        if earned
        else "- Still at the start of the roadmap — suggest beginner-friendly projects I can honestly build and list!"
    )
    return (
        f"Help me write honest, clear resume bullet points and portfolio tips for '{track}'. "
        f"Do NOT invent experience I don't have. Here are my current skills:\n{listed}"
    )


def build_project_idea_prompt(track: str, skills: list[CareerSkillRecord]) -> str:
    next_up = [s.skill_name for s in skills if s.status != "Confident"][:3]
    focus = ", ".join(next_up) if next_up else track
    return (
        f"Suggest 3 realistic, portfolio-worthy mini-projects for an AI&DS 2nd-year student targeting '{track}'. "
        f"Each project should help me practice: {focus}. Include difficulty, tools, and time needed."
    )
