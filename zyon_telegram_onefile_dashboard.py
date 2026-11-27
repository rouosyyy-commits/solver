# -*- coding: utf-8 -*-
# ZYON — Qureo + SPX Telegram bot (single-file)
# Put your Telegram bot token and owner numeric ID below.
# Run with Python 3.10+; install: pip install python-telegram-bot==21.10 requests

BOT_TOKEN = "9219149356:AAGJj25jvuqTvo65r_0_nAHcqtmnyqwMjmo:"
OWNER_ID = 5697294848  # Your numeric Telegram user ID

import asyncio
import contextlib
import io
import re
import sys
import threading
import traceback
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (Application, CommandHandler, MessageHandler, CallbackQueryHandler,
                          ContextTypes, filters)

import importlib
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor


def ensure_packages():
    try:
        importlib.import_module("requests")
    except ImportError:
        cmd = [sys.executable, "-m", "pip", "install", "-q", "requests"]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if res.returncode != 0:
            subprocess.check_call(
                cmd + ["--break-system-packages"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )


ensure_packages()

import requests
from requests.adapters import HTTPAdapter

BASE = "https://me-tp.qureo.education/api/study"
LOGIN = "https://me-portal.qureo.education/oauth2/password-login"
USERINFO = "https://me-portal.qureo.education/oauth2/userinfo"
TP_HOME = "https://me-tp.qureo.education/"

SPX_BASE = "https://egy.app.spx-learning-square.com/api/v1"
SPX_ORIGIN = "https://egy.app.spx-learning-square.com"

MONEY_FILE = "money.json"

TIMEOUT = 25
REQ_RETRIES = 4
CHAPTER_RETRIES = 5
FAST_WORKERS = 3

G = "\033[92m"
R = "\033[91m"
Y = "\033[93m"
B = "\033[94m"
M = "\033[95m"
C = "\033[96m"
W = "\033[97m"
BOLD = "\033[1m"
RST = "\033[0m"

LANG_MAP = {
    "ar": "Arabic",
    "en": "English",
    "ja": "Japanese",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
}

_thread_local = threading.local()
_money_lock = threading.Lock()
_money_cache = None


def banner():
    print(f"""{C}{BOLD}
╔══════════════════════════════════════════════════════════╗
║    🔥  QUREO + SPX AUTO SOLVER PRO — Grade 1 & 2  🔥    ║
║   🐍 Python  +  ⚡ JavaScript  +  💰 Financial Literacy  ║
╚══════════════════════════════════════════════════════════╝
{RST}""", flush=True)


def ok(msg):   print(f"{G}[+]{RST} {msg}", flush=True)
def err(msg):  print(f"{R}[-]{RST} {msg}", flush=True)
def warn(msg): print(f"{Y}[!]{RST} {msg}", flush=True)
def info(msg): print(f"{B}[>]{RST} {msg}", flush=True)
def done(msg): print(f"{M}[#]{RST} {msg}", flush=True)


def safe_json(r):
    if r is None:
        return None
    try:
        return r.json()
    except Exception:
        return None


def get_lang_label(code):
    c = (code or "").lower()
    return LANG_MAP.get(c, c.upper() if c else "Unknown")


def _save_money_cache_unlocked():
    tmp_file = f"{MONEY_FILE}.tmp"
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(_money_cache, f, indent=2, ensure_ascii=False)
    os.replace(tmp_file, MONEY_FILE)


def _ensure_money_cache_unlocked():
    global _money_cache
    if _money_cache is not None:
        return _money_cache
    data = None
    if os.path.exists(MONEY_FILE):
        try:
            with open(MONEY_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = {
                    "chapters": loaded.get("chapters") if isinstance(loaded.get("chapters"), dict) else {},
                    "tests": loaded.get("tests") if isinstance(loaded.get("tests"), dict) else {},
                }
        except Exception:
            data = None
    if data is None:
        data = {"chapters": {}, "tests": {}}
        _money_cache = data
        _save_money_cache_unlocked()
    else:
        _money_cache = data
    return _money_cache


def load_money_cache():
    with _money_lock:
        return _ensure_money_cache_unlocked()


def get_money_answer(section, key):
    with _money_lock:
        cache = _ensure_money_cache_unlocked()
        return cache[section].get(str(key))


def set_money_answer(section, key, value):
    with _money_lock:
        cache = _ensure_money_cache_unlocked()
        k = str(key)
        if cache[section].get(k) != value:
            cache[section][k] = value
            _save_money_cache_unlocked()


def delete_money_answer(section, key):
    with _money_lock:
        cache = _ensure_money_cache_unlocked()
        k = str(key)
        if k in cache[section]:
            cache[section].pop(k, None)
            _save_money_cache_unlocked()


def update_money_answers(section, updates, removals=None):
    with _money_lock:
        cache = _ensure_money_cache_unlocked()
        changed = False
        for k in (removals or []):
            sk = str(k)
            if sk in cache[section]:
                cache[section].pop(sk, None)
                changed = True
        for k, v in (updates or {}).items():
            sk = str(k)
            if cache[section].get(sk) != v:
                cache[section][sk] = v
                changed = True
        if changed:
            _save_money_cache_unlocked()


def create_session(headers=None):
    s = requests.Session()
    adapter = HTTPAdapter(pool_connections=16, pool_maxsize=16)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    if headers:
        s.headers.update(headers)
    return s


def snapshot_session(s):
    return dict(s.headers), s.cookies.copy()


def get_worker_session(headers_snap, cookies_snap):
    ws = getattr(_thread_local, "session", None)
    if ws is None:
        ws = create_session()
        _thread_local.session = ws
    ws.headers.clear()
    ws.headers.update(headers_snap)
    ws.cookies.clear()
    ws.cookies.update(cookies_snap)
    return ws


def req_safe(s, method, url, **kwargs):
    kwargs.setdefault("timeout", TIMEOUT)
    last_exc = None
    for attempt in range(REQ_RETRIES):
        try:
            r = s.request(method, url, **kwargs)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < REQ_RETRIES - 1:
                time.sleep(0.5 * (attempt + 1))
                continue
            return r
        except requests.exceptions.RequestException as exc:
            last_exc = exc
            if attempt < REQ_RETRIES - 1:
                time.sleep(0.6 * (attempt + 1))
    raise last_exc


def login(student_id, password):
    s = create_session({
        'User-Agent': "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
        'Content-Type': "application/json",
        'origin': "https://me-portal.qureo.education",
        'referer': "https://me-portal.qureo.education/login",
        'accept-language': "en-US,en;q=0.9,ar;q=0.8",
    })
    r = req_safe(
        s, "POST", LOGIN,
        data=json.dumps({"student_id": student_id, "password": password}),
        allow_redirects=False,
    )
    if r.status_code not in (200, 302):
        raise RuntimeError(f"Login failed (status {r.status_code})")
    u = req_safe(s, "GET", USERINFO)
    userinfo = safe_json(u) or {}
    if not userinfo.get("id"):
        raise RuntimeError("Logged in, but failed to retrieve account info. Check your Student ID and Password.")
    return s, userinfo


def detect_account_info(userinfo):
    lang_code = userinfo.get("lang_code", "ar")
    lang_label = "Arabic" if lang_code == "ar" else "English / Languages"
    raw_courses = userinfo.get("available_courses") or []
    real_courses = [
        c for c in raw_courses
        if "trial" not in (c.get("course_code") or "").lower()
        and "trial" not in (c.get("content_id") or "").lower()
    ]
    if not real_courses:
        real_courses = raw_courses
    has_python = any("python" in ((c.get("course_code") or c.get("content_id") or "").lower()) for c in real_courses)
    is_grade_two = len(real_courses) >= 2 or has_python
    if is_grade_two:
        stage_label = f"Grade 2 / Multi-Course ({len(real_courses)} courses + Financial Literacy)"
    elif len(real_courses) == 1:
        stage_label = "Grade 1 (Single Course)"
    else:
        stage_label = "Unknown"
    return lang_code, lang_label, stage_label, real_courses, is_grade_two


def get_course_label(course):
    cid = course.get("content_id", "")
    code = (course.get("course_code") or cid).lower()
    clang = course.get("course_lang_code", "")
    lang_txt = "Arabic" if clang == "ar" else ("English" if clang == "en" else clang)
    if "python" in code:
        name = "🐍 Python"
    elif "javascript" in code:
        name = "⚡ JavaScript"
    elif "java" in code:
        name = "☕ Java"
    else:
        name = f"📘 {cid}"
    return f"{name} [{lang_txt}] — ({cid})"


def select_course(s, content_id):
    s.headers.update({'referer': TP_HOME})
    s.cookies.set("student_selected_content_id", content_id, domain="me-tp.qureo.education")
    req_safe(s, "GET", f"{TP_HOME}?content_id={content_id}", allow_redirects=False)
    me = req_safe(s, "GET", f"{BASE}/students/me", allow_redirects=True)
    return safe_json(me) or {}


def get_section_id(s, content_id):
    r = req_safe(s, "GET", f"{BASE}/courses/{content_id}")
    data = safe_json(r) or {}
    basic = data.get("basic_section")
    if isinstance(basic, dict) and basic.get("id") is not None:
        return basic["id"]
    sections = data.get("sections")
    if isinstance(sections, list) and sections:
        first = sections[0]
        if isinstance(first, dict) and first.get("id") is not None:
            return first["id"]
    if content_id == "javascript_ar":
        return 5
    return None


def get_chapter(s, cid):
    return safe_json(req_safe(s, "GET", f"{BASE}/chapters/{cid}")) or {}


def get_lecture(s, lid):
    return safe_json(req_safe(s, "GET", f"{BASE}/lectures/{lid}")) or {}


def get_test_state(s, cid):
    return safe_json(req_safe(s, "GET", f"{BASE}/students/chapters/{cid}/test")) or {}


def get_test_questions(s, cid):
    data = safe_json(req_safe(s, "GET", f"{BASE}/chapters/{cid}/test"))
    return data if isinstance(data, list) else []


def get_test_result(s, cid, is_review):
    path = "review/result" if is_review else "test/result"
    data = safe_json(req_safe(s, "GET", f"{BASE}/students/chapters/{cid}/{path}"))
    if isinstance(data, dict) and "result" in data:
        return data["result"]
    return data or {}


def extract_correct_answers(result):
    answers = {}
    for c in result.get("choice_results", []):
        qid = c["question_id"]
        correct = next((ch["choice"]["id"] for ch in c.get("choices", []) if ch.get("correct")), None)
        if correct:
            answers[qid] = ("choice", correct)
    for d in result.get("description_results", []):
        qid = d["question_id"]
        model = d.get("model_answer")
        if model:
            answers[qid] = ("desc", model)
    return answers


def try_start_lecture(s, lid):
    r = req_safe(s, "PUT", f"{BASE}/students/lectures/{lid}")
    if r.status_code in (200, 204):
        return True
    data = safe_json(r) or {}
    return bool(data.get("already_started"))


def solve_try_talk(s, t, default_lang="javascript"):
    talk_type = t.get("type", "try")
    body = t.get("body") or {}
    codes = body.get("codes", [])
    if not codes:
        return True
    code = next((c for c in codes if c.get("editable")), codes[0])
    editor_type = body.get("editor_type", "code")
    lang = code.get("lang") or default_lang

    if editor_type == "demo":
        req_safe(
            s, "PUT", f"{BASE}/students/lecture-talks/{t['id']}",
            json={"value": {f"{talk_type}_demo": {"lang": lang, "answer": code.get("code") or ""}}},
        )
        return True

    if editor_type in ("part", "line"):
        placeholders = code.get("placeholders") or []
        if not placeholders:
            return True
        partial_answers = [
            {"name": p.get("name", ""), "code": p.get("model_answer", "")}
            for p in placeholders
        ]
        r = req_safe(
            s, "PUT", f"{BASE}/students/lecture-talks/{t['id']}",
            json={"value": {f"{talk_type}_partial": {"lang": lang, "answers": partial_answers}}},
        )
        if r.status_code == 200:
            return True
        values = [p.get("model_answer", "") for p in placeholders]
        answer = json.dumps({"parts": values})
        r = req_safe(
            s, "PUT", f"{BASE}/students/lecture-talks/{t['id']}",
            json={"value": {talk_type: {"lang": lang, "answer": answer}}},
        )
        return r.status_code == 200

    answer = code.get("model_answer") or ""
    if not answer:
        return True

    r = req_safe(
        s, "PUT", f"{BASE}/students/lecture-talks/{t['id']}",
        json={"value": {talk_type: {"lang": lang, "answer": answer}}},
    )
    return r.status_code == 200


def solve_talk(s, t, default_lang="javascript"):
    ttype = t.get("type")
    body = t.get("body") or {}
    if ttype in ("choice_question", "choice_survey"):
        choices = body.get("choices", [])
        if not choices:
            return True
        r = req_safe(
            s, "PUT", f"{BASE}/students/lecture-talks/{t['id']}",
            json={"value": {ttype: {"value": choices[0]["value"]}}},
        )
        return r.status_code == 200
    if ttype == "puzzle":
        model = body.get("model_answer")
        if not model:
            cards = body.get("cards") or []
            model = [c.get("id", "") for c in cards if isinstance(c, dict) and c.get("id")]
        if not model:
            return True
        r = req_safe(
            s, "PUT", f"{BASE}/students/lecture-talks/{t['id']}",
            json={"value": {"puzzle": {"answer": model}}},
        )
        return r.status_code == 200
    if ttype in ("try", "try_large"):
        return solve_try_talk(s, t, default_lang)
    return True


def complete_lecture(s, lid):
    r = req_safe(s, "PUT", f"{BASE}/students/lectures/{lid}/complete")
    return r.status_code in (200, 204)


def start_test(s, cid):
    r = req_safe(s, "PUT", f"{BASE}/students/chapters/{cid}/test")
    return r.status_code in (200, 204)


def answer_question(s, qid, typ, val, is_review):
    path = "review-questions" if is_review else "test-questions"
    if typ == "choice":
        r = req_safe(
            s, "PUT", f"{BASE}/students/{path}/{qid}/answer/choice",
            json={"choice_id": val},
        )
    else:
        r = req_safe(
            s, "PUT", f"{BASE}/students/{path}/{qid}/answer/description",
            json={"answer_code": val},
        )
    return r.status_code == 200


def solve_lectures(s, lectures, default_lang="javascript", pool=None):
    for lec in lectures:
        lid = lec["id"]
        try_start_lecture(s, lid)
        lec_data = get_lecture(s, lid)
        talks = [
            t for t in lec_data.get("talks", [])
            if t.get("type") in ("choice_question", "choice_survey", "puzzle", "try", "try_large")
        ]
        if pool and len(talks) > 1:
            h_snap, c_snap = snapshot_session(s)
            futs = [
                (t, pool.submit(lambda talk=t: solve_talk(get_worker_session(h_snap, c_snap), talk, default_lang)))
                for t in talks
            ]
            for t, f in futs:
                if not f.result():
                    solve_talk(s, t, default_lang)
        else:
            for t in talks:
                solve_talk(s, t, default_lang)

        if not complete_lecture(s, lid):
            for t in talks:
                solve_talk(s, t, default_lang)
            complete_lecture(s, lid)


def get_dummy_code(q, default_lang):
    descs = q.get("descriptions") or []
    editable = next((d for d in descs if isinstance(d, dict) and d.get("editable")), descs[0] if descs else {})
    lang = (editable.get("lang") if isinstance(editable, dict) else None) or default_lang
    if "python" in lang.lower():
        return "print()"
    return "console.log();"


def _submit_question_items(s, items, is_review, pool=None):
    if not items:
        return 0
    if not pool or len(items) == 1:
        solved = 0
        for qid, typ, val in items:
            if answer_question(s, qid, typ, val, is_review):
                solved += 1
        return solved

    head = items[:-1]
    tail = items[-1]
    solved = 0
    h_snap, c_snap = snapshot_session(s)
    futs = [
        (it, pool.submit(lambda item=it: answer_question(get_worker_session(h_snap, c_snap), item[0], item[1], item[2], is_review)))
        for it in head
    ]
    for it, f in futs:
        if f.result():
            solved += 1
        elif answer_question(s, it[0], it[1], it[2], is_review):
            solved += 1

    if answer_question(s, tail[0], tail[1], tail[2], is_review):
        solved += 1
    return solved


def fill_dummy_answers(s, questions, is_review, default_lang="javascript", pool=None):
    items = []
    for q in questions:
        if not isinstance(q, dict) or "question" not in q:
            continue
        qid = q["question"]["id"]
        choices = q.get("choices")
        if choices:
            items.append((qid, "choice", choices[0]["id"]))
        elif q.get("descriptions") is not None:
            items.append((qid, "desc", get_dummy_code(q, default_lang)))
    _submit_question_items(s, items, is_review, pool)


def solve_with_answers(s, questions, answers, is_review, pool=None):
    items = []
    for q in questions:
        if not isinstance(q, dict) or "question" not in q:
            continue
        qid = q["question"]["id"]
        if qid in answers:
            typ, val = answers[qid]
            items.append((qid, typ, val))
    return _submit_question_items(s, items, is_review, pool)


def wait_for_result(s, cid, is_review, target, expect_full=False):
    result = {}
    for delay in (0.35, 0.5, 0.7, 1.0):
        time.sleep(delay)
        result = get_test_result(s, cid, is_review)
        if expect_full:
            if (result.get("correct_count") or 0) >= target:
                return result
        else:
            if len(extract_correct_answers(result)) >= target:
                return result
    return result


def solve_chapter(s, cid, seq, test_type, is_review, default_lang="javascript", pool=None):
    ch = get_chapter(s, cid)
    if not ch or "chapter" not in ch:
        err(f"Failed to fetch chapter {cid}")
        return "RETRY"

    chapter = ch["chapter"]
    lectures = sorted(ch.get("lectures", []), key=lambda l: l["seq"])
    total = chapter["question_count"]

    info(f"Chapter {cid} (Level {seq} | {test_type}): {len(lectures)} lectures, {total} questions")

    state = get_test_state(s, cid)
    result = get_test_result(s, cid, is_review)
    correct = result.get("correct_count", 0) or 0

    if not state.get("work_in_process") and state.get("visible_result") and correct >= total:
        ok(f"  Already completed with full score — {correct}/{total} ⭐")
        return "OK"

    solve_lectures(s, lectures, default_lang, pool)
    ok("  Lectures completed ✅")

    if total == 0:
        ok("  No test in this chapter — skipped!")
        return "OK"

    if correct >= total:
        ok(f"  Test already completed — {correct}/{total} ⭐")
        return "OK"

    if state.get("work_in_process"):
        warn("  Test already in progress — continuing to full score")
    elif correct > 0 and correct < total:
        warn(f"  Previously scored {correct}/{total} — upgrading to full score")
    else:
        info("  Starting test...")

    started = start_test(s, cid)
    if not started:
        warn("  Notice: start_test did not return 200, verifying...")
    time.sleep(0.15)

    questions = get_test_questions(s, cid)
    if not questions:
        err("  No questions returned from server (previous chapter is likely incomplete)")
        return "LOCKED"

    answers = extract_correct_answers(result)

    if len(answers) < len(questions):
        info(f"  First pass to extract model answers ({len(answers)} known)")
        fill_dummy_answers(s, questions, is_review, default_lang, pool)

        result = wait_for_result(s, cid, is_review, len(questions), expect_full=False)
        correct = result.get("correct_count", 0) or 0
        answers = extract_correct_answers(result)
        info(f"  After first pass: {correct}/{total} | extracted answers: {len(answers)}")

        if correct >= total:
            ok(f"  Completed on the first pass! — {correct}/{total} 🏆")
            return "OK"

        warn("  Starting second attempt with correct answers...")
        start_test(s, cid)
        time.sleep(0.2)
        questions = get_test_questions(s, cid)
        if not questions:
            err("  Failed to restart test")
            return "RETRY"

    solve_with_answers(s, questions, answers, is_review, pool)
    result = wait_for_result(s, cid, is_review, total, expect_full=True)
    correct = result.get("correct_count", 0) or 0
    diamond = result.get("diamond", 0) or 0

    if correct >= total:
        ok(f"  Completed! — {correct}/{total} | 💎 Diamonds: {diamond}")
        return "OK"

    warn(f"  Still short of full score — {correct}/{total}")

    answers = extract_correct_answers(result)
    if len(answers) >= total:
        warn("  Final sequential retry for full score...")
        start_test(s, cid)
        time.sleep(0.3)
        questions = get_test_questions(s, cid)
        if questions:
            solve_with_answers(s, questions, answers, is_review, pool=None)
            result = wait_for_result(s, cid, is_review, total, expect_full=True)
            correct = result.get("correct_count", 0) or 0
            diamond = result.get("diamond", 0) or 0
            if correct >= total:
                ok(f"  Completed after retry! — {correct}/{total} | 💎 {diamond}")
                return "OK"
            err(f"  Reached {correct}/{total}")
            return "RETRY"
    else:
        err(f"  Incomplete extracted answers ({len(answers)}/{total})")
    return "RETRY"


def run_course(s, course, start_seq=0):
    content_id = course["content_id"]
    default_lang = "python" if "python" in content_id.lower() else "javascript"

    print(f"\n{C}{BOLD}{'═' * 58}{RST}")
    info(f"Starting course: {W}{BOLD}{get_course_label(course)}{RST}")
    print(f"{C}{BOLD}{'═' * 58}{RST}", flush=True)

    select_course(s, content_id)
    section_id = get_section_id(s, content_id)
    if section_id is None:
        err(f"Failed to resolve section ID for course {content_id}")
        return False

    ok(f"Auto-detected section: section_id = {section_id}")

    chapters = (safe_json(req_safe(s, "GET", f"{BASE}/sections/{section_id}")) or {}).get("chapters", [])
    if not chapters:
        err(f"No chapters returned for course {content_id}")
        return False

    chapters.sort(key=lambda c: c.get("seq", 0))
    idx = next((i for i, ch in enumerate(chapters) if ch.get("seq", 0) >= start_seq), len(chapters))
    info(f"Total chapters: {len(chapters)} | Starting from level {start_seq}")
    print(flush=True)

    retries = {}
    backtracks = {}

    with ThreadPoolExecutor(max_workers=FAST_WORKERS) as pool:
        while idx < len(chapters):
            ch = chapters[idx]
            cid = ch["id"]
            seq = ch.get("seq", 0)
            test_type = ch.get("test_type", "review")
            is_review = test_type == "review"

            try:
                status = solve_chapter(s, cid, seq, test_type, is_review, default_lang, pool)
            except KeyboardInterrupt:
                raise
            except requests.exceptions.Timeout:
                err(f"Chapter {cid} — request timed out")
                status = "RETRY"
            except Exception as e:
                err(f"Chapter {cid} — error: {e}")
                status = "RETRY"

            if status == "OK":
                ok(f"تم الانتهاء من المرحلة {seq} بنجاح ✅")
                retries[cid] = 0
                backtracks[cid] = 0
                idx += 1
                print(flush=True)
                continue

            if status == "LOCKED" and idx > 0 and backtracks.get(cid, 0) < 3:
                backtracks[cid] = backtracks.get(cid, 0) + 1
                prev_ch = chapters[idx - 1]
                warn(f"Chapter {cid} is locked — backtracking to chapter {prev_ch['id']} (level {prev_ch.get('seq', 0)})...")
                idx -= 1
                time.sleep(1.0)
                print(flush=True)
                continue

            retries[cid] = retries.get(cid, 0) + 1
            if retries[cid] <= CHAPTER_RETRIES:
                warn(f"Retrying chapter {cid} without skipping (attempt {retries[cid]}/{CHAPTER_RETRIES})...")
                if retries[cid] >= 3:
                    select_course(s, content_id)
                time.sleep(1.5)
                print(flush=True)
                continue

            err(f"Stopped at chapter {cid} after {CHAPTER_RETRIES} retries because subsequent chapters require it.")
            return False

    done(f"Course {content_id} fully completed! 🎉")
    return True


def spx_login(login_id, password):
    s = create_session({
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:159.0) Gecko/20100101 Firefox/159.0",
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Origin": SPX_ORIGIN,
        "Referer": f"{SPX_ORIGIN}/login",
        "Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8,en;q=0.7",
    })
    r = req_safe(s, "POST", f"{SPX_BASE}/auth/login", json={"login_id": login_id, "password": password})
    body = safe_json(r) or {}
    if r.status_code != 200 or not body.get("success"):
        raise RuntimeError(f"Financial Literacy (SPX) login failed (status {r.status_code})")
    me_r = req_safe(s, "GET", f"{SPX_BASE}/auth/me")
    me_body = safe_json(me_r) or {}
    userinfo = me_body.get("data") or body.get("data") or {}
    if not userinfo.get("id"):
        raise RuntimeError("Failed to retrieve Financial Literacy (SPX) account info.")
    return s, userinfo


def spx_get_subjects(s):
    r = req_safe(s, "GET", f"{SPX_BASE}/subjects")
    data = (safe_json(r) or {}).get("data") or []
    real_subjects = [
        sub for sub in data
        if sub.get("kind") != "game" and (sub.get("total_items") or 0) > 0
    ]
    return real_subjects if real_subjects else [sub for sub in data if sub.get("kind") != "game"]


def spx_get_subject_label(sub):
    sid = sub.get("id", "")
    name = sub.get("name") or sub.get("course_code") or f"Subject {sid}"
    lang_txt = get_lang_label(sub.get("language", ""))
    pct = sub.get("progress_pct", 0) or 0
    comp = sub.get("completed_items", 0) or 0
    tot = sub.get("total_items", 0) or 0
    return f"💰 {name} [{lang_txt}] — (ID: {sid} | Progress: {comp}/{tot} — {pct:.1f}%)"


def spx_get_curriculum(s, subject_id):
    r = req_safe(s, "GET", f"{SPX_BASE}/subjects/{subject_id}/curriculum")
    data = (safe_json(r) or {}).get("data")
    return data if isinstance(data, list) else []


def _spx_solve_block(h_snap, c_snap, chapter_id, block):
    ws = get_worker_session(h_snap, c_snap)
    block_id = block["id"]
    opts = block.get("options") or []
    if not opts:
        return False

    cache_key = f"{chapter_id}:{block_id}"
    cached_opt_id = get_money_answer("chapters", cache_key)
    opt_ids = {o["id"] for o in opts}

    if cached_opt_id is not None and cached_opt_id in opt_ids:
        ans_r = req_safe(
            ws, "POST", f"{SPX_BASE}/chapters/{chapter_id}/answer",
            json={"block_id": block_id, "selected_option_id": cached_opt_id, "hint_used": 0},
        )
        ans_data = (safe_json(ans_r) or {}).get("data") or {}
        if ans_r.status_code == 200 and ans_data.get("is_correct"):
            return True
        delete_money_answer("chapters", cache_key)

    for opt in opts:
        if opt["id"] == cached_opt_id:
            continue
        ans_r = req_safe(
            ws, "POST", f"{SPX_BASE}/chapters/{chapter_id}/answer",
            json={"block_id": block_id, "selected_option_id": opt["id"], "hint_used": 0},
        )
        ans_data = (safe_json(ans_r) or {}).get("data") or {}
        if ans_r.status_code == 200 and ans_data.get("is_correct"):
            set_money_answer("chapters", cache_key, opt["id"])
            return True
    return False


def spx_solve_chapter(s, subject_id, chapter_id, title="", pool=None):
    r = req_safe(s, "GET", f"{SPX_BASE}/chapters/{chapter_id}/blocks")
    if r.status_code != 200:
        err(f"Failed to fetch lesson {chapter_id} (status {r.status_code})")
        return False

    data = (safe_json(r) or {}).get("data") or {}
    chapter_info = data.get("chapter") or {}
    if chapter_info.get("is_completed"):
        ok("  Already completed ✅")
        return True

    cleared_ids = set(chapter_info.get("cleared_block_ids") or [])
    blocks = data.get("blocks") or []
    q_blocks = [
        b for b in blocks
        if b.get("type") == "question" and b.get("id") not in cleared_ids
    ]

    info(f"Lesson [{chapter_id}] {title}: {len(q_blocks)} remaining questions")

    solved = 0
    h_snap, c_snap = snapshot_session(s)
    if pool and len(q_blocks) > 1:
        futs = [pool.submit(_spx_solve_block, h_snap, c_snap, chapter_id, blk) for blk in q_blocks]
        for f in futs:
            if f.result():
                solved += 1
    else:
        for blk in q_blocks:
            if _spx_solve_block(h_snap, c_snap, chapter_id, blk):
                solved += 1

    comp_r = req_safe(s, "POST", f"{SPX_BASE}/chapters/{chapter_id}/complete", json={})
    comp_body = safe_json(comp_r) or {}
    if comp_r.status_code == 200 and comp_body.get("success"):
        stars = (comp_body.get("data") or {}).get("star_score", 5)
        ok(f"  Lesson completed ({solved}/{len(q_blocks)}) — ⭐ {stars}")
        try:
            req_safe(s, "POST", f"{SPX_BASE}/subjects/{subject_id}/achievements/unlock", json={})
        except Exception:
            pass
        return True

    err(f"  Failed to complete lesson {chapter_id} (status {comp_r.status_code})")
    return False


def spx_complete_review(s, review_id, title=""):
    info(f"Review [{review_id}] {title}")
    req_safe(s, "GET", f"{SPX_BASE}/reviews/{review_id}/items")
    r = req_safe(s, "POST", f"{SPX_BASE}/reviews/{review_id}/complete", json={})
    body = safe_json(r) or {}
    if r.status_code == 200 and body.get("success"):
        ok("  Review completed ✅")
        return True
    err(f"  Failed to complete review {review_id} (status {r.status_code})")
    return False


def _spx_put_test_answer(h_snap, c_snap, test_id, tq_id, selected_id):
    ws = get_worker_session(h_snap, c_snap)
    r = req_safe(
        ws, "PUT", f"{SPX_BASE}/tests/{test_id}/questions/{tq_id}/answer",
        json={"selected_option_id": selected_id},
    )
    return r.status_code == 200


def spx_solve_test(s, test_id, title="", passing_score=80, pool=None):
    info(f"Test [{test_id}] {title} (passing score: {passing_score}%)")

    known_correct = {}
    tried_wrong = {}
    best_passed = False
    max_rounds = 10

    for rnd in range(1, max_rounds + 1):
        start_r = req_safe(s, "POST", f"{SPX_BASE}/tests/{test_id}/start", json={})
        if start_r.status_code != 200:
            if best_passed:
                ok("  Test already completed ✅")
                return True
            err(f"  Failed to start test (status {start_r.status_code})")
            return False

        data = (safe_json(start_r) or {}).get("data") or {}
        test_questions = data.get("test_questions") or []
        options_dict = data.get("options") or {}

        if not test_questions:
            err("  No questions returned from server")
            return False

        cached_hits = 0
        for tq in test_questions:
            q_id = str(tq["question_id"])
            if q_id in known_correct:
                continue
            opts = options_dict.get(q_id) or []
            saved_opt = get_money_answer("tests", q_id)
            bad = tried_wrong.get(q_id, set())
            if saved_opt is not None and saved_opt not in bad and any(o["id"] == saved_opt for o in opts):
                known_correct[q_id] = saved_opt
                cached_hits += 1

        if rnd == 1:
            if cached_hits:
                info(f"  Round {rnd} using {cached_hits}/{len(test_questions)} saved answers from {MONEY_FILE}...")
            else:
                info(f"  Round {rnd} discovering correct answers ({len(test_questions)} questions)...")
        else:
            warn(f"  Round {rnd} with known answers ({len(known_correct)}/{len(test_questions)} known)...")

        chosen_map = {}
        futs = []
        h_snap, c_snap = snapshot_session(s)
        for tq in test_questions:
            tq_id = tq["id"]
            q_id = str(tq["question_id"])
            opts = options_dict.get(q_id) or []
            if not opts:
                continue

            if q_id in known_correct and any(o["id"] == known_correct[q_id] for o in opts):
                selected_id = known_correct[q_id]
            else:
                known_correct.pop(q_id, None)
                bad = tried_wrong.get(q_id, set())
                selected_id = next((o["id"] for o in opts if o["id"] not in bad), opts[0]["id"])

            chosen_map[tq_id] = (q_id, selected_id)
            if pool:
                futs.append(pool.submit(_spx_put_test_answer, h_snap, c_snap, test_id, tq_id, selected_id))
            else:
                _spx_put_test_answer(h_snap, c_snap, test_id, tq_id, selected_id)

        for f in futs:
            f.result()

        sub_r = req_safe(s, "POST", f"{SPX_BASE}/tests/{test_id}/submit", json={})
        sub_body = safe_json(sub_r) or {}
        if sub_r.status_code != 200 or not sub_body.get("success"):
            err(f"  Failed to submit test (status {sub_r.status_code})")
            return best_passed

        sub_data = sub_body.get("data") or {}
        resp_info = sub_data.get("response") or {}
        score = resp_info.get("total_score", 0) or 0
        if resp_info.get("passed"):
            best_passed = True

        cache_updates = {}
        cache_removals = []

        for qr in sub_data.get("question_responses") or []:
            tq_id = qr.get("test_question_id")
            if tq_id not in chosen_map:
                continue
            q_id, opt_id = chosen_map[tq_id]
            if qr.get("correct_option_id") is not None:
                correct_id = qr["correct_option_id"]
                known_correct[q_id] = correct_id
                cache_updates[q_id] = correct_id
            elif qr.get("is_correct"):
                known_correct[q_id] = opt_id
                cache_updates[q_id] = opt_id
            else:
                if known_correct.get(q_id) == opt_id:
                    known_correct.pop(q_id, None)
                    cache_removals.append(q_id)
                tried_wrong.setdefault(q_id, set()).add(opt_id)

        if cache_updates or cache_removals:
            update_money_answers("tests", cache_updates, cache_removals)

        info(f"  Round {rnd} result: {score}% | known: {len(known_correct)}/{len(test_questions)}")

        if score >= 100:
            ok("  Test completed at 100%! 🏆")
            return True

        time.sleep(0.15)

    if best_passed:
        ok("  Test passed successfully ✅")
        return True
    err(f"  Could not reach 100% on test {test_id} after {max_rounds} rounds")
    return False


def run_spx_subject(s, subject, start_unit=1):
    load_money_cache()
    subject_id = subject["id"]
    s.headers.update({"Referer": f"{SPX_ORIGIN}/subjects/{subject_id}/curriculum"})

    print(f"\n{C}{BOLD}{'═' * 58}{RST}")
    info(f"Starting subject: {W}{BOLD}{spx_get_subject_label(subject)}{RST}")
    print(f"{C}{BOLD}{'═' * 58}{RST}", flush=True)

    req_safe(s, "POST", f"{SPX_BASE}/subjects/{subject_id}/media-cookie", json={})

    processed = 0
    item_retries = {}

    with ThreadPoolExecutor(max_workers=FAST_WORKERS) as pool:
        while True:
            curriculum = spx_get_curriculum(s, subject_id)
            if not curriculum:
                err(f"No curriculum returned for subject {subject_id}")
                return False

            next_item = None
            next_unit_order = 0
            for u_idx, unit in enumerate(curriculum, 1):
                u_order = unit.get("unit_order") or u_idx
                if u_order < start_unit:
                    continue
                for item in unit.get("items") or []:
                    if item.get("is_unlocked") and not item.get("is_completed"):
                        next_item = item
                        next_unit_order = u_order
                        break
                if next_item:
                    break

            if not next_item:
                break

            item_id = next_item["id"]
            item_type = next_item.get("item_type", "")
            title = next_item.get("title", "")

            print(f"{M}─── Unit {next_unit_order} | {item_type} ───{RST}", flush=True)
            try:
                if item_type == "chapter":
                    success = spx_solve_chapter(s, subject_id, item_id, title, pool)
                elif item_type == "review":
                    success = spx_complete_review(s, item_id, title)
                elif item_type == "test":
                    passing = next_item.get("passing_score", 80) or 80
                    success = spx_solve_test(s, item_id, title, passing, pool)
                else:
                    warn(f"Unknown item type: {item_type} (ID: {item_id})")
                    return False
            except KeyboardInterrupt:
                raise
            except requests.exceptions.Timeout:
                err(f"Item {item_id} — request timed out")
                success = False
            except Exception as e:
                err(f"Item {item_id} — error: {e}")
                success = False

            if not success:
                item_retries[item_id] = item_retries.get(item_id, 0) + 1
                if item_retries[item_id] <= CHAPTER_RETRIES:
                    warn(f"Retrying item {item_id} (attempt {item_retries[item_id]}/{CHAPTER_RETRIES})...")
                    time.sleep(1.5)
                    continue
                err(f"Stopped at item {item_id} after {CHAPTER_RETRIES} retries.")
                return False

            item_retries[item_id] = 0
            processed += 1
            ok(f"تم الانتهاء من الوحدة {next_unit_order}: {title} ✅")
            print(flush=True)

    done(f"Subject {subject.get('name', subject_id)} fully completed ({processed} new items solved)! 🎉")
    return True


def run_spx_all(sid, pw, start_unit=1):
    cache = load_money_cache()
    ok(f"Answer cache ready: {MONEY_FILE} ({len(cache['chapters'])} lessons, {len(cache['tests'])} tests)")
    info("Logging into Financial Literacy platform (SPX)...")
    spx_s, _ = spx_login(sid, pw)
    subjects = spx_get_subjects(spx_s)
    if not subjects:
        warn("No Financial Literacy subjects available on this account.")
        return
    for sub in subjects:
        run_spx_subject(spx_s, sub, start_unit)


# ---------------- Telegram interface ----------------
from concurrent.futures import ThreadPoolExecutor

OWNER = int(OWNER_ID)
executor = ThreadPoolExecutor(max_workers=2)
active_runs = set()

class TelegramLogStream:
    """Capture stdout from the worker and forward readable progress to Telegram."""
    def __init__(self, loop, queue):
        self.loop, self.queue, self.buf = loop, queue, ""
    def write(self, text):
        if not text:
            return 0
        self.buf += str(text)
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            line = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
            if line:
                self.loop.call_soon_threadsafe(self.queue.put_nowait, line[:3500])
        return len(text)
    def flush(self):
        if self.buf.strip():
            line = re.sub(r"\x1b\[[0-9;]*m", "", self.buf).strip()
            self.loop.call_soon_threadsafe(self.queue.put_nowait, line[:3500])
        self.buf = ""

async def authorized(update):
    return bool(update.effective_user and update.effective_user.id == OWNER)

async def say(update, text, **kwargs):
    if update.effective_message:
        await update.effective_message.reply_text(text, **kwargs)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await authorized(update):
        return
    context.user_data.clear()
    await say(update, "🤖 أهلاً بيك في ZYON BOT\n\nابعت Student ID الخاص بحسابك:")
    context.user_data['step'] = 'student_id'

async def text_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await authorized(update):
        return
    step = context.user_data.get('step')
    if not step:
        await say(update, "اكتب /start للبدء من جديد.")
        return
    value = (update.message.text or '').strip()
    if step == 'student_id':
        if not value:
            await say(update, "Student ID غير صالح. ابعته تاني.")
            return
        context.user_data['sid'] = value
        context.user_data['step'] = 'password'
        await say(update, "تمام. ابعت كلمة المرور دلوقتي. هحاول أحذف رسالتها بعد استلامها.")
        return
    if step == 'password':
        if not value:
            await say(update, "كلمة المرور فاضية. ابعتها تاني.")
            return
        context.user_data['pw'] = value
        context.user_data['step'] = 'checking'
        try:
            await update.message.delete()
        except Exception:
            pass
        status = await update.effective_message.reply_text("⏳ جاري التحقق من بيانات الدخول...")
        try:
            s, userinfo = await asyncio.get_running_loop().run_in_executor(
                executor, login, context.user_data['sid'], context.user_data['pw'])
            lang_code, lang_label, stage_label, courses, is_grade_two = detect_account_info(userinfo)
            if not courses:
                raise RuntimeError('الحساب لا يحتوي على مواد متاحة.')
            context.user_data.update({
                'userinfo': userinfo, 'stage_label': stage_label, 'lang_label': lang_label,
                'courses': courses, 'is_grade_two': is_grade_two,
                'step': 'menu' if is_grade_two else 'grade1_level'
            })
            await status.edit_text(
                f"✅ تسجيل الدخول ناجح\n\n📚 المرحلة: {stage_label}\n🌐 اللغة: {lang_label}\n\n" +
                ("اختار المطلوب:" if is_grade_two else f"المادة المتاحة: {get_course_label(courses[0])}\nابعت رقم المستوى اللي تحب تبدأ منه (0 للبداية):"))
            if is_grade_two:
                await show_subject_menu(update, context)
        except Exception as e:
            context.user_data['step'] = 'password'
            await status.edit_text(f"❌ تعذر تسجيل الدخول: {str(e)[:700]}\n\nابعت كلمة المرور مرة تانية أو /start لإعادة البدء.")
        return
    if step in ('grade1_level', 'qureo_level', 'spx_unit'):
        if not value.isdigit() or (step == 'spx_unit' and int(value) < 1):
            await say(update, "ابعت رقم صحيح من فضلك.")
            return
        if step == 'grade1_level':
            context.user_data['start_seq'] = int(value)
            context.user_data['selection'] = [('qureo', context.user_data['courses'][0], get_course_label(context.user_data['courses'][0]))]
            await launch_run(update, context)
        elif step == 'qureo_level':
            context.user_data['start_seq'] = int(value)
            if context.user_data.get('need_spx'):
                context.user_data['step'] = 'spx_unit'
                await say(update, "تمام. ابعت رقم الوحدة اللي تبدأ منها في Financial Literacy (1 للبداية):")
            else:
                await launch_run(update, context)
        else:
            context.user_data['start_unit'] = int(value)
            await launch_run(update, context)

async def show_subject_menu(update, context):
    courses = context.user_data['courses']
    rows = [[InlineKeyboardButton('🚀 كل المواد', callback_data='pick:all')]]
    for i, course in enumerate(courses):
        rows.append([InlineKeyboardButton(f'📘 {get_course_label(course)[:50]}', callback_data=f'pick:q:{i}')])
    rows.append([InlineKeyboardButton('💰 Financial Literacy فقط', callback_data='pick:spx')])
    await update.effective_message.reply_text('📋 قائمة المواد — اختار مادة أو كل المواد:', reply_markup=InlineKeyboardMarkup(rows))

async def choose_subject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not await authorized(update):
        await q.answer('غير مصرح', show_alert=True)
        return
    await q.answer()
    choice = q.data.split(':', 1)[1]
    courses = context.user_data['courses']
    if choice == 'all':
        selection = [('qureo', c, get_course_label(c)) for c in courses] + [('spx', None, 'Financial Literacy')]
    elif choice == 'spx':
        selection = [('spx', None, 'Financial Literacy')]
    elif choice.startswith('q:'):
        index = int(choice.split(':')[1])
        if index < 0 or index >= len(courses):
            await q.edit_message_text('اختيار غير صالح. اكتب /start من جديد.')
            return
        c = courses[index]
        selection = [('qureo', c, get_course_label(c))]
    else:
        return
    context.user_data['selection'] = selection
    has_q = any(x[0] == 'qureo' for x in selection)
    has_s = any(x[0] == 'spx' for x in selection)
    context.user_data['need_spx'] = has_s
    await q.edit_message_text('✅ اختيارك: ' + ', '.join(x[2] for x in selection))
    if has_q:
        context.user_data['step'] = 'qureo_level'
        await q.message.reply_text('ابعت رقم مستوى Qureo اللي تبدأ منه (0 للبداية):')
    elif has_s:
        context.user_data['step'] = 'spx_unit'
        await q.message.reply_text('ابعت رقم وحدة Financial Literacy اللي تبدأ منها (1 للبداية):')

async def launch_run(update, context):
    chat_id = update.effective_chat.id
    if chat_id in active_runs:
        await say(update, '⚠️ فيه تشغيل شغال بالفعل.')
        return
    active_runs.add(chat_id)
    context.user_data['step'] = 'running'
    context.user_data['running'] = True
    app = context.application
    dashboard_message = await update.effective_message.reply_text(
        "⏳ جاري تجهيز التشغيل...\n\n🎯 لم يبدأ الحل بعد\n📊 التقدم: 0%\n\n📝 آخر النشاطات:\n• في انتظار أول تحديث"
    )
    sid, pw = context.user_data['sid'], context.user_data['pw']
    selection = context.user_data['selection']
    start_seq = context.user_data.get('start_seq', 0)
    start_unit = context.user_data.get('start_unit', 1)
    loop = asyncio.get_running_loop()
    q = asyncio.Queue()
    context.user_data['log_queue'] = q
    context.user_data['recent_logs'] = []

    async def forward_logs():
        history = []
        completed = 0
        total = None
        current = "جاري تسجيل الدخول وتجهيز المواد..."
        last_render = ""
        last_edit = 0.0

        async def render(force=False):
            nonlocal last_render, last_edit
            percent = int(completed * 100 / total) if total else None
            progress_line = f"📊 التقدم: {percent}%" if percent is not None else f"📊 تم إنجاز {completed} مرحلة/وحدة"
            chapter_line = f"🎯 الفصل: {completed}/{total}" if total else "🎯 جاري تنفيذ المادة الحالية"
            recent = history[-5:] or ["في انتظار أول تحديث"]
            body = (
                "⏳ جاري الحل...\n"
                "━━━━━━━━━━━━━━\n"
                f"{chapter_line}\n"
                f"{progress_line}\n"
                f"⚙️ الحالة: {current}\n"
                "━━━━━━━━━━━━━━\n"
                "📝 آخر النشاطات:\n" + "\n".join("• " + x for x in recent)
            )
            if body == last_render:
                return
            now = asyncio.get_running_loop().time()
            if not force and now - last_edit < 1.2:
                return
            try:
                await dashboard_message.edit_text(body[:4000])
                last_render = body
                last_edit = now
            except Exception:
                pass

        while True:
            try:
                item = await asyncio.wait_for(q.get(), timeout=1.0)
            except asyncio.TimeoutError:
                await render()
                continue
            if item is None:
                break
            cleaned = re.sub(r"\x1b\[[0-9;]*m", "", str(item)).strip()
            if not cleaned:
                continue

            m_total = re.search(r"Total chapters:\s*(\d+)", cleaned, re.I)
            if m_total:
                total = int(m_total.group(1))
                completed = 0
                current = f"بدأت مادة جديدة — عدد الفصول {total}"

            m_qureo = re.search(r"تم الانتهاء من المرحلة\s+(\d+)\s+بنجاح", cleaned)
            m_spx = re.search(r"تم الانتهاء من الوحدة\s+(\d+)", cleaned)
            if m_qureo or m_spx:
                completed += 1
                current = f"تم حل {'الفصل ' + m_qureo.group(1) if m_qureo else 'الوحدة ' + m_spx.group(1)} بنجاح ✅"
                history.append(current)
            elif "fully completed" in cleaned.lower():
                current = "اكتملت المادة بالكامل 🎉"
                history.append(current)
            elif cleaned.startswith(("❌", "[-]")) or "error:" in cleaned.lower() or "stopped at" in cleaned.lower():
                current = "فيه مشكلة أثناء التنفيذ — راجع آخر نشاط"
                history.append(cleaned[:180])
            elif any(word in cleaned.lower() for word in ("starting course", "starting subject", "chapter ", "lesson [", "starting test", "round ")):
                current = cleaned[:180]
            elif cleaned.startswith(("تم الانتهاء", "Test completed", "Review completed")):
                history.append(cleaned[:180])

            history = history[-12:]
            context.user_data.setdefault("recent_logs", []).append(cleaned)
            context.user_data["recent_logs"] = context.user_data["recent_logs"][-30:]
            await render()

        await render(force=True)

    log_task = asyncio.create_task(forward_logs())
    def worker():
        stream = TelegramLogStream(loop, q)
        try:
            with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                banner()
                for kind, obj, label in selection:
                    if kind == 'qureo':
                        run_course(login(sid, pw)[0], obj, start_seq)
                    else:
                        run_spx_all(sid, pw, start_unit)
                print('🎉 تم إنهاء كل المهام المختارة بنجاح!')
        except Exception as exc:
            print(f'❌ توقف التشغيل بسبب خطأ: {exc}')
            traceback.print_exc()
        finally:
            stream.flush()
            loop.call_soon_threadsafe(q.put_nowait, None)
    future = loop.run_in_executor(executor, worker)
    async def finish():
        try:
            await future
        finally:
            await log_task
            active_runs.discard(chat_id)
            context.user_data['running'] = False
            context.user_data['step'] = None
            try:
                await dashboard_message.edit_text(
                    "🏁 انتهى التشغيل\n━━━━━━━━━━━━━━\n"
                    "🎉 تم إنهاء كل المهام المختارة.\n"
                    "اكتب /start لتشغيل مهمة جديدة."
                )
            except Exception:
                pass
    asyncio.create_task(finish())

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await authorized(update): return
    running = bool(context.user_data.get('running'))
    await say(update, '🟢 التشغيل مستمر.' if running else '⚪ لا يوجد تشغيل حالي.')

async def logs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await authorized(update): return
    recent = context.user_data.get('recent_logs', [])
    await say(update, '\n'.join(recent[-15:]) if recent else 'لا توجد سجلات حتى الآن.')

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await authorized(update): return
    await say(update, '⚠️ لا يمكن إيقاف طلب شبكة جارٍ بأمان من داخل البوت. انتظر انتهاء المرحلة الحالية، أو أوقف البرنامج من بيئة تشغيل Python.')

async def error_handler(update, context):
    # Avoid exposing credentials or full tracebacks to Telegram.
    if update and update.effective_chat and update.effective_user and update.effective_user.id == OWNER:
        await context.bot.send_message(chat_id=update.effective_chat.id, text='❌ حصل خطأ غير متوقع. راجع بيئة تشغيل Python.')

def main_bot():
    if BOT_TOKEN == 'PASTE_YOUR_BOT_TOKEN_HERE' or not OWNER_ID:
        raise SystemExit('Set BOT_TOKEN and OWNER_ID at the top of this file first.')
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('status', status))
    app.add_handler(CommandHandler('logs', logs))
    app.add_handler(CommandHandler('stop', cancel))
    app.add_handler(CallbackQueryHandler(choose_subject, pattern=r'^pick:'))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_input))
    app.add_error_handler(error_handler)
    print('ZYON Telegram bot is running...')
    app.run_polling(drop_pending_updates=True)

if __name__ == '__main__':
    main_bot()
