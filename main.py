import os
import json
import time
import sqlite3
from datetime import datetime
from typing import Dict, Any, List, Tuple

import streamlit as st
import requests

# Optional: use Hugging Face Inference Client if available
try:
    from huggingface_hub import InferenceClient
except Exception:
    InferenceClient = None

# Database utilities

DB_PATH = "quiz.db"

def get_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)


def init_db():
    conn = get_conn()
    cur = conn.cursor()

    # Users table (simple hash for demo; replace with bcrypt/argon2 for prod)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE,
            password_hash TEXT
        )
        """
    )

    # Submissions (stores overall attempt summary)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            language TEXT,
            difficulty TEXT,
            total_score INTEGER,
            max_score INTEGER,
            passed INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    # Submission details per question
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS submission_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            submission_id INTEGER,
            question TEXT,
            points INTEGER,
            user_code TEXT,
            expected_output TEXT,
            user_output TEXT,
            status TEXT, -- CORRECT / INCORRECT / SKIPPED / ERROR
            solution TEXT
        )
        """
    )

    conn.commit()
    conn.close()


def hash_pw(pw: str) -> str:
    # Minimalistic hash (demo only). For production use bcrypt/argon2.
    import hashlib
    salt = "static_salt_for_demo"  # replace with per-user salt in production
    return hashlib.sha256((salt + pw).encode()).hexdigest()


def create_user(username: str, password: str) -> Tuple[bool, str]:
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, hash_pw(password)),
        )
        conn.commit()
        return True, "Account created"
    except sqlite3.IntegrityError:
        return False, "Username already exists"
    finally:
        conn.close()


def authenticate(username: str, password: str) -> Tuple[bool, int]:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, password_hash FROM users WHERE username=?",
        (username,),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return False, -1
    uid, phash = row
    return (hash_pw(password) == phash), uid


def save_submission(user_id: int, language: str, difficulty: str,
                    total_score: int, max_score: int, passed: bool,
                    items: List[Dict[str, Any]]):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO submissions (user_id, language, difficulty, total_score, max_score, passed) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, language, difficulty, total_score, max_score, 1 if passed else 0),
    )
    submission_id = cur.lastrowid

    for it in items:
        cur.execute(
            """
            INSERT INTO submission_items (submission_id, question, points, user_code, expected_output, user_output, status, solution)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                submission_id,
                it.get("question", ""),
                int(it.get("points", 0)),
                it.get("user_code", ""),
                it.get("expected_output", ""),
                it.get("user_output", ""),
                it.get("status", ""),
                it.get("solution", ""),
            ),
        )

    conn.commit()
    conn.close()


# LLM: Generate coding questions via Hugging Face

HF_MODEL = os.getenv("HF_MODEL", "mistralai/Mistral-7B-Instruct-v0.2")
HF_TOKEN = os.getenv("HF_TOKEN", os.getenv("HUGGINGFACEHUB_API_TOKEN"))


def generate_questions(language: str, difficulty: str, n: int = 3) -> List[Dict[str, Any]]:
    """Generate questions using InferenceClient"""
    
    if not HF_TOKEN:
        try:
            token = st.secrets["HF_TOKEN"]
        except Exception:
            token = None
    else:
        token = HF_TOKEN
    
    if not token:
        st.error("⚠️ No Hugging Face token found. Please set HF_TOKEN.")
        return []
    
    if InferenceClient is None:
        st.error("huggingface_hub not installed. Run: pip install huggingface_hub")
        return []
    
    prompt = f"""Generate {n} programming questions in {language} of {difficulty} difficulty.

Return ONLY a valid JSON array. Each question must have these exact fields:
- "question": string (the problem statement)
- "example_input": string (stdin input for the program)
- "example_output": string (expected stdout - must be a STRING)
- "solution": string (working {language} code)
- "points": integer (5-10)

CRITICAL RULES:
1. ALL values must be strings except "points" which is a number
2. Use \\n for newlines in code, not actual newlines
3. example_output MUST be a string, even for boolean results (use "True" not True)
4. Use only ASCII characters in code (>= not ≥)
5. Return ONLY the JSON array, no commentary

Example format:
[
  {{
    "question": "Write a program to add two numbers",
    "example_input": "5\\n3",
    "example_output": "8",
    "solution": "a = int(input())\\nb = int(input())\\nprint(a + b)",
    "points": 5
  }}
]"""

    try:
        client = InferenceClient(
            model=HF_MODEL,
            token=token
        )
        
        messages = [{"role": "user", "content": prompt}]
        response = client.chat_completion(
            messages=messages,
            max_tokens=2000,
            temperature=0.7
        )
        
        response_text = response.choices[0].message.content
        #st.write("🔍 RAW RESPONSE:", response_text)

    except Exception as e:
        import traceback
        error_msg = str(e)
        
        st.error("❌ LLM request failed")
        
        if "403" in error_msg and "permissions" in error_msg.lower():
            st.warning("🔑 **Token Permission Issue**")
            st.info("""
Your Hugging Face token doesn't have the required permissions.

**To fix this:**
1. Go to https://huggingface.co/settings/tokens
2. Create a new token OR edit your existing token
3. Enable: ✅ **"Make calls to serverless Inference API"**
4. Copy the token and update your HF_TOKEN environment variable or .streamlit/secrets.toml
            """)
        else:
            st.write("Error message:", error_msg)
            st.write("Traceback:", traceback.format_exc())
        
        return []

    txt = response_text.strip()

    # Remove markdown fences if any
    if txt.startswith("```"):
        txt = txt.strip("`\n ")
        if "\n" in txt:
            first_line, rest = txt.split("\n", 1)
            if first_line.lower().strip() in ("json", "javascript", "js"):
                txt = rest
    
    # Fix common JSON issues from LLM output
    # Replace unquoted boolean values
    txt = txt.replace(': True', ': true')
    txt = txt.replace(': False', ': false')
    txt = txt.replace(': None', ': null')
    
    # Replace problematic unicode characters
    txt = txt.replace('≥', '>=')
    txt = txt.replace('≤', '<=')
    txt = txt.replace('≠', '!=')
    
    try:
        data = json.loads(txt)
        cleaned = []
        for q in data:
            cleaned.append({
                "question": str(q.get("question", "")).strip(),
                "example_input": str(q.get("example_input", "")).strip(),
                "example_output": str(q.get("example_output", "")).strip(),
                "solution": str(q.get("solution", "")).strip(),
                "points": int(q.get("points", 5)),
            })
        return cleaned

    except Exception as e:
        st.error(f"❌ JSON parsing failed: {e}")
        st.write("⚠️ Raw response that couldn't be parsed:", txt)
        return []
    

# Judge0: Execute user code safely

JUDGE0_URL = os.getenv("JUDGE0_URL", "https://ce.judge0.com")

# Language IDs for Judge0 CE (may vary by deployment)
LANGUAGE_IDS = {
    "Python": 71,
    "Java": 62,
    "C": 50,
    "C++": 54,
    "JavaScript": 63,
}


def run_on_judge0(language: str, source_code: str, stdin_text: str) -> Dict[str, Any]:
    lang_id = LANGUAGE_IDS.get(language)
    if not lang_id:
        return {"status": "ERROR", "stdout": "", "stderr": f"Unsupported language: {language}"}

    url = f"{JUDGE0_URL}/submissions/?base64_encoded=false&wait=true"
    payload = {
        "language_id": lang_id,
        "source_code": source_code,
        "stdin": stdin_text,
    }
    try:
        r = requests.post(url, json=payload, timeout=60)
        r.raise_for_status()
        data = r.json()
        # Normalize outputs
        stdout = (data.get("stdout") or "").rstrip("\n")
        stderr = (data.get("stderr") or "").strip()
        status_descr = (data.get("status") or {}).get("description", "Unknown")
        return {"status": status_descr, "stdout": stdout, "stderr": stderr}
    except Exception as e:
        return {"status": "ERROR", "stdout": "", "stderr": str(e)}



# Streamlit UI

st.set_page_config(page_title="Code Arena", layout="wide")

# Initialize DB on first run
init_db()

# Session state defaults
if "auth" not in st.session_state:
    st.session_state.auth = {"logged_in": False, "user_id": None, "username": None}
if "questions" not in st.session_state:
    st.session_state.questions = []  # list of dicts
if "answers" not in st.session_state:
    st.session_state.answers = {}  # q_idx -> code string
if "result" not in st.session_state:
    st.session_state.result = None
if "question_version" not in st.session_state:
    st.session_state.question_version = 0    


def logout():
    st.session_state.auth = {"logged_in": False, "user_id": None, "username": None}
    st.session_state.questions = []
    st.session_state.answers = {}
    st.session_state.result = None


# Sidebar: Auth
with st.sidebar:
    st.header("🔐 Authentication")
    if not st.session_state.auth["logged_in"]:
        tab_login, tab_signup, tab_settings = st.tabs(["Login", "Signup", "Settings"])

        with tab_login:
            u = st.text_input("Username", key="login_u")
            p = st.text_input("Password", type="password", key="login_p")
            if st.button("Login"):
                ok, uid = authenticate(u.strip(), p)
                if ok:
                    st.session_state.auth = {"logged_in": True, "user_id": uid, "username": u.strip()}
                    st.success("Logged in!")
                else:
                    st.error("Invalid credentials")

        with tab_signup:
            nu = st.text_input("New username", key="su_u")
            npw = st.text_input("New password", type="password", key="su_p")
            if st.button("Create account"):
                if len(nu.strip()) < 3 or len(npw) < 4:
                    st.warning("Username min 3 chars, password min 4 chars")
                else:
                    ok, msg = create_user(nu.strip(), npw)
                    if ok:
                        st.success("Account created. Please login.")
                    else:
                        st.error(msg)

        with tab_settings:
            st.caption("ℹ️ Set secrets via environment or .streamlit/secrets.toml")
            st.code("""
# .streamlit/secrets.toml
HF_TOKEN = "xxxxxxxx"
JUDGE0_URL = "https://ce.judge0.com"
HF_MODEL = "mistralai/Mistral-7B-Instruct-v0.2"
""", language="toml")
    else:
        st.success(f"Logged in as {st.session_state.auth['username']}")
        st.button("Logout", on_click=logout, type="secondary")


# Main app
st.title("AI-Powered CodeArena")

if not st.session_state.auth["logged_in"]:
    st.info("Please login or sign up from the sidebar to continue.")
    st.stop()

# Language & difficulty selection
col1, col2, col3 = st.columns([1, 1, 2])
with col1:
    language = st.selectbox("Programming Language", ["Python", "Java", "C", "C++", "JavaScript"], index=0)
with col2:
    difficulty = st.radio("Difficulty", ["Easy", "Medium", "Hard"], index=1, horizontal=True)
with col3:
    n_questions = st.slider("Number of questions", 1, 5, 3)

# Generation controls
gen_col, clear_col, pass_col = st.columns([2, 1, 1])
with gen_col:
    if st.button("Generate Questions"):
        with st.spinner("Generating questions..."):
            try:
                qs = generate_questions(language, difficulty, n_questions)
                st.session_state.questions = qs
                st.session_state.answers = {i: "" for i in range(len(qs))}
                st.session_state.result = None
                st.session_state.question_version += 1  
                st.success(f"Generated {len(qs)} questions")
            except Exception as e:
                st.error(str(e))
with clear_col:
    if st.button("🔄 Clear Results", help="Clear previous results to start fresh"):
        st.session_state.answers = {i: "" for i in range(len(st.session_state.questions))}
        st.session_state.result = None
        st.rerun()
with pass_col:
    passing_mode = st.selectbox("Passing rule", ["40% of max", "Custom points"], index=0)
    custom_pass = 0
    if passing_mode == "Custom points" and st.session_state.questions:
        max_pts = sum(q.get("points", 0) for q in st.session_state.questions)
        custom_pass = st.number_input("Minimum passing points", min_value=0, max_value=max_pts, value=max(1, int(0.4*max_pts)))
st.markdown("---")

# Show questions
if st.session_state.questions:
    st.subheader("📋 Questions")
    for i, q in enumerate(st.session_state.questions):
        with st.expander(f"Q{i+1} · {q['points']} pts | {q['question'][:72]}...", expanded=True):
            st.write(q["question"])
            st.caption(f"Example input (stdin):\n{q['example_input'] if q['example_input'] else '(none)'}")
            st.caption(f"Expected output:\n{q['example_output']}")
            st.caption("Your code:")
            unique_key = f"code_{i}_v{st.session_state.question_version}"
            st.session_state.answers[i] = st.text_area(
                label=f"code_{i}",
                value=st.session_state.answers.get(i, ""),
                key=unique_key,
                height=180,
                placeholder=f"Write your {language} code here...",
            )
            
            # Run button for testing
            col_run, col_clear = st.columns([1, 4])
            with col_run:
                if st.button(f"▶️ Run", key=f"run_{i}_v{st.session_state.question_version}"):
                    code = st.session_state.answers.get(i, "").strip()
                    if not code:
                        st.warning("Please write some code first!")
                    else:
                        with st.spinner("Running your code..."):
                            result = run_on_judge0(language, code, q["example_input"])
                            
                            st.write("**Your Output:**")
                            if result["status"] == "Accepted":
                                st.success(f"Status: {result['status']}")
                            else:
                                st.error(f"Status: {result['status']}")
                            
                            if result["stdout"]:
                                st.code(result["stdout"], language=None)
                            else:
                                st.info("(no output)")
                            
                            if result["stderr"]:
                                st.error("**Error/Warning:**")
                                st.code(result["stderr"], language=None)
                            
                            # Compare with expected
                            if result["stdout"] == q["example_output"].rstrip("\n"):
                                st.success("✅ Output matches expected output!")
                            else:
                                st.warning("⚠️ Output doesn't match expected output")

    if st.button("Submit Test", use_container_width=True):
        with st.spinner("Evaluating your solutions on Judge0..."):
            results = []
            total = 0
            max_score = sum(q.get("points", 0) for q in st.session_state.questions)

            for i, q in enumerate(st.session_state.questions):
                code = (st.session_state.answers.get(i) or "").strip()
                if not code:
                    results.append({
                        "question": q["question"],
                        "points": q["points"],
                        "user_code": "",
                        "expected_output": q["example_output"],
                        "user_output": "",
                        "status": "SKIPPED",
                        "solution": q["solution"],
                    })
                    continue

                exec_res = run_on_judge0(language, code, q["example_input"])  
                user_out = exec_res.get("stdout", "")
                status = exec_res.get("status", "")

                # Exact match including whitespace after rstrip of trailing newline
                is_correct = (user_out == q["example_output"].rstrip("\n")) and ("Accepted" in status or status in ("Accepted", "OK", "Success", "Compilation succeeded"))

                got = q["points"] if is_correct else 0
                total += got

                results.append({
                    "question": q["question"],
                    "points": q["points"],
                    "user_code": code,
                    "expected_output": q["example_output"],
                    "user_output": user_out,
                    "status": "CORRECT" if is_correct else ("ERROR" if status == "ERROR" else "INCORRECT"),
                    "solution": q["solution"],
                })

            # Passing rule
            if passing_mode == "40% of max":
                passing_points = int(0.4 * max_score)
            else:
                passing_points = int(custom_pass)

            passed = total >= passing_points

            # Persist
            save_submission(
                user_id=st.session_state.auth["user_id"],
                language=language,
                difficulty=difficulty,
                total_score=total,
                max_score=max_score,
                passed=passed,
                items=results,
            )

            st.session_state.result = {
                "total": total,
                "max": max_score,
                "passed": passed,
                "passing_points": passing_points,
                "items": results,
            }

# Results view
if st.session_state.result:
    st.markdown("---")
    st.subheader("📊 Results")
    r = st.session_state.result
    status_badge = "✅ Passed" if r["passed"] else "❌ Failed"
    st.write(f"**Score:** {r['total']} / {r['max']}  |  **Passing:** {r['passing_points']}  |  **Status:** {status_badge}")

    for idx, it in enumerate(r["items"]):
        with st.expander(f"Result Q{idx+1} · {it['points']} pts · {it['status']}"):
            st.write(it["question"])
            st.code(it["user_code"] or "(no answer)")
            st.text_area("Your output", it.get("user_output", ""), height=80, disabled=True, key=f"result_output_{idx}")
            st.text_area("Expected output", it.get("expected_output", ""), height=80, disabled=True, key=f"result_expected_{idx}")
            if it["status"] in ("INCORRECT", "SKIPPED", "ERROR"):
                st.caption("✅ Reference solution:")
                st.code(it.get("solution", ""))

    st.success("Results saved to SQLite.")

# past attempts summary
with st.expander("🗂️ View your past attempts"):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, language, difficulty, total_score, max_score, passed, created_at FROM submissions WHERE user_id=? ORDER BY created_at DESC",
        (st.session_state.auth["user_id"],),
    )
    rows = cur.fetchall()
    conn.close()
    if not rows:
        st.info("No past attempts yet.")
    else:
        import pandas as pd
        df = pd.DataFrame(rows, columns=["submission_id", "language", "difficulty", "score", "max", "passed", "created_at"])
        df["passed"] = df["passed"].map({1: "Yes", 0: "No"})
        st.dataframe(df, use_container_width=True)

# Footer
st.caption("Built with Streamlit · LLM (Hugging Face) · Judge0 · SQLite | Demo security: do not use in production without hardening.")