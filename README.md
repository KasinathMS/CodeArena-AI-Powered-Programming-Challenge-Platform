# CodeArena — AI-Powered Programming Challenge Platform

**CodeArena** is an interactive platform where users can test and improve their programming skills by solving real coding challenges directly in the browser. Challenges are **generated dynamically using AI**, and users can **write, run, and evaluate code instantly** — without any manual setup or compilation tools.

---

## Key Features

- **User Login & Signup** (Stored securely using SQLite)
- **AI-Generated Programming Challenges**
  - Languages Supported: *Python, Java, C, C++, JavaScript*
  - Difficulty Levels: *Easy | Medium | Hard*
- **In-Browser Coding & Execution** using **Judge0 API**
- **Automatic Scoring System**
- **Custom or Auto Pass Criteria**
- **Submission History & Answer Review**

---

## Technologies Used

| Feature              | Technology Used |
|---------------------|------------------|
| UI Framework        | Streamlit        |
| Authentication & Storage | SQLite          |
| AI Challenge Generation | Hugging Face Inference API (`mistralai/Mistral-7B-Instruct-v0.2`) |
| Code Execution      | Judge0 CE API    |

---

## Installation

## 1️⃣Install Dependencies
```bash
pip install streamlit sqlite3 requests huggingface_hub
```

## 2️⃣Configure API Keys

Create:
```bash
.streamlit/secrets.toml
```
Add:
```toml
HF_TOKEN = "your_huggingface_token"
JUDGE0_URL = "https://ce.judge0.com"
HF_MODEL = "mistralai/Mistral-7B-Instruct-v0.2"
```

## Features in Action

| Step              | What Happens                                                                 |
|-------------------|-------------------------------------------------------------------------------|
| **Login**      | User enters credentials to access the platform                              |
| **Choose Language** | Select from Python / Java / C / C++ / JavaScript                        |
| **Select Difficulty** | Choose difficulty level — Easy / Medium / Hard                        |
| **AI Generates Challenges** | Coding problems are generated dynamically using an LLM        |
| **Code & Run** | User writes code and executes instantly using Judge0 API                    |
| **Submit Answers** | System evaluates solutions and assigns points                          |
| **View Results** | Total score and pass/fail status displayed                                |
| **Review Answers** | Correct answers shown for any wrong or skipped questions                |
