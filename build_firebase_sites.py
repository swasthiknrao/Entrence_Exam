"""Build static Firebase Hosting bundles for talentia2k26 (exam) and talentia2k26-admin."""

from datetime import datetime
import json
import os
import re
import shutil

TALENTIA_API = "https://hdajljrpnnxiopflrmkd.supabase.co/functions/v1/talentia-api"
ROOT = os.path.dirname(os.path.abspath(__file__))
EXAM_DIR = os.path.join(ROOT, "hosting_exam")
ADMIN_DIR = os.path.join(ROOT, "hosting_admin")


def ensure_clean_dir(path: str):
    if os.path.isdir(path):
        shutil.rmtree(path)
    os.makedirs(path, exist_ok=True)


def copy_static_files(dest_static: str, filenames: list[str]):
    os.makedirs(dest_static, exist_ok=True)
    src_static = os.path.join(ROOT, "static")
    for name in filenames:
        src = os.path.join(src_static, name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(dest_static, name))


def build_exam_login() -> str:
    html = open(os.path.join(ROOT, "templates", "login.html"), encoding="utf-8").read()
    # Replace Jinja error block & variables
    html = re.sub(
        r"\{% if error %\}.*?\{% endif %\}",
        '<div class="login-error-banner" id="serverErrorBanner" style="display:none;"></div>',
        html,
        flags=re.S,
    )
    html = html.replace("{{ year }}", "2026")
    html = html.replace("let examEnabled = {{ 'true' if exam_enabled else 'false' }};", "let examEnabled = false;")

    # Replace Jinja duration/sections block with live fetch from TALENTIA_API + '/quiz-status'
    old_meta_js = """            const duration = '{{ duration }}' === 'None' ? null : Number('{{ duration }}');
            const sections = JSON.parse('{{ sections|tojson }}');"""
    new_meta_js = f"""            const TALENTIA_API = {json.dumps(TALENTIA_API)};
            let duration = 30;
            let sections = {{}};
            try {{
                const statusResp = await fetch(TALENTIA_API + '/quiz-status', {{ cache: 'no-store' }});
                if (statusResp.ok) {{
                    const st = await statusResp.json();
                    duration = st.duration || 30;
                    sections = st.sections || {{}};
                    examEnabled = Boolean(st.exam_enabled);
                }}
            }} catch (e) {{}}"""
    assert old_meta_js in html, "Could not locate duration/sections block in login.html"
    html = html.replace(old_meta_js, new_meta_js)
    html = html.replace("document.addEventListener('DOMContentLoaded', function() {", "document.addEventListener('DOMContentLoaded', async function() {")

    # Point /api/quiz-status & /api/check-auid to TALENTIA_API
    html = html.replace("fetch('/api/quiz-status'", f"fetch({json.dumps(TALENTIA_API)} + '/quiz-status'")
    html = html.replace("fetch(`/api/check-auid?auid=", f"fetch(`{TALENTIA_API}/check-auid?auid=")

    # Skip redundant pollQuizGate() round-trip before /submit-login (server checks exam_enabled directly)
    old_submit_flow = """                isSubmitting = true;
                submitButton.disabled = true;
                submitButton.innerHTML = '<span>Checking...</span>';

                await pollQuizGate();

                if (!examEnabled) {
                    isSubmitting = false;
                    submitButton.innerHTML = '<span id="beginBtnLabel">Start Quiz</span><span aria-hidden="true">&rarr;</span>';
                    validateForm();
                    showGateAlert();
                    return;
                }

                submitButton.innerHTML = '<span>Starting...</span>';
                sessionStorage.setItem('name', document.getElementById('name').value.trim());
                sessionStorage.setItem('studentClass', document.getElementById('studentClass').value.trim());
                sessionStorage.setItem('augsId', normalizedAuid);
                sessionStorage.setItem('section', document.getElementById('section').value.trim());
                form.submit();"""

    new_submit_flow = f"""                isSubmitting = true;
                submitButton.disabled = true;
                submitButton.innerHTML = '<span>Starting...</span>';
                const ctrl = new AbortController();
                const reqTimer = setTimeout(() => ctrl.abort(), 9000);
                try {{
                    const loginResp = await fetch({json.dumps(TALENTIA_API)} + '/submit-login', {{
                        method: 'POST',
                        signal: ctrl.signal,
                        headers: {{ 'Content-Type': 'application/json' }},
                        body: JSON.stringify({{
                            name: document.getElementById('name').value.trim(),
                            studentClass: document.getElementById('studentClass').value.trim(),
                            augsId: normalizedAuid,
                            section: document.getElementById('section').value.trim(),
                            deviceType: document.getElementById('deviceType').value,
                            deviceDetail: document.getElementById('deviceDetail').value
                        }})
                    }});
                    clearTimeout(reqTimer);
                    const loginData = await loginResp.json().catch(() => ({{}}));
                    if (loginResp.status === 403) {{
                        isSubmitting = false;
                        submitButton.innerHTML = '<span id="beginBtnLabel">Start Quiz</span><span aria-hidden="true">&rarr;</span>';
                        validateForm();
                        showGateAlert();
                        return;
                    }}
                    if (!loginResp.ok || !loginData.success) {{
                        const errBanner = document.getElementById('serverErrorBanner');
                        if (errBanner) {{
                            errBanner.textContent = loginData.error || 'Could not enter quiz. Please check your details.';
                            errBanner.style.display = 'block';
                        }}
                        isSubmitting = false;
                        submitButton.innerHTML = '<span id="beginBtnLabel">Start Quiz</span><span aria-hidden="true">&rarr;</span>';
                        validateForm();
                        return;
                    }}
                    sessionStorage.setItem('studentId', loginData.student_id);
                    sessionStorage.setItem('name', document.getElementById('name').value.trim());
                    sessionStorage.setItem('studentClass', document.getElementById('studentClass').value.trim());
                    sessionStorage.setItem('augsId', normalizedAuid);
                    sessionStorage.setItem('section', document.getElementById('section').value.trim());
                    window.location.replace('/exam');
                }} catch (err) {{
                    clearTimeout(reqTimer);
                    isSubmitting = false;
                    submitButton.innerHTML = '<span id="beginBtnLabel">Start Quiz</span><span aria-hidden="true">&rarr;</span>';
                    validateForm();
                    alert(err && err.name === 'AbortError' ? 'Connection timed out. Please tap Start Quiz again.' : 'Network error starting quiz. Please try again.');
                }}"""
    assert old_submit_flow in html, "Could not locate submit flow block in login.html"
    html = html.replace(old_submit_flow, new_submit_flow)

    # Remove unneeded firebase-config.js module script in static login (uses TALENTIA_API)
    html = html.replace('<script type="module" src="/static/firebase-config.js?v=4"></script>\n', '')
    return html


def build_exam_page() -> str:
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    html = html.replace('<script type="module" src="/static/firebase-config.js?v=6"></script>\n', '')
    html = html.replace("{{ current_date }}", '<span id="currentDateVal"></span>')
    html = html.replace("parseInt('{{ duration|default(120) }}', 10)", "30")

    # Inject studentId in getStudentInfo()
    old_info = """        function getStudentInfo() {
            return {
                name: sessionStorage.getItem('name') || '',"""
    new_info = """        function getStudentInfo() {
            return {
                studentId: sessionStorage.getItem('studentId') || '',
                name: sessionStorage.getItem('name') || '',"""
    assert old_info in html, "Could not locate getStudentInfo in index.html"
    html = html.replace(old_info, new_info)

    # Set currentDateVal & load duration/quiz status before starting timer in window.onload
    old_onload = """            if (!studentInfo.name) {
                window.location.href = '/';
                return;
            }"""
    new_onload = f"""            if (!studentInfo.name || !sessionStorage.getItem('studentId')) {{
                window.location.replace('/');
                return;
            }}
            const dateEl = document.getElementById('currentDateVal');
            if (dateEl) {{
                dateEl.textContent = new Date().toLocaleDateString('en-US', {{ month: 'long', day: 'numeric', year: 'numeric' }});
            }}"""
    assert old_onload in html, "Could not locate onload guard in index.html"
    html = html.replace(old_onload, new_onload)

    # Fetch duration from /quiz-status in window.onload before opening disclaimer
    old_start_timer = "            openExamDisclaimer();"
    new_start_timer = f"""            fetch({json.dumps(TALENTIA_API)} + '/quiz-status', {{ cache: 'no-store' }})
                .then(r => r.ok ? r.json() : null)
                .then(st => {{
                    if (st && st.exam_enabled === false) {{
                        window.location.replace('/restart');
                        return;
                    }}
                    examDuration = (st && st.duration) ? Number(st.duration) : 30;
                    openExamDisclaimer();
                }})
                .catch(() => openExamDisclaimer());"""
    assert old_start_timer in html, "Could not locate openExamDisclaimer in index.html"
    html = html.replace(old_start_timer, new_start_timer)

    # Point endpoints to TALENTIA_API and pass studentId
    html = html.replace("fetch('/api/questions')", f"fetch({json.dumps(TALENTIA_API)} + '/questions', {{ cache: 'no-store' }})")
    html = html.replace("fetch('/api/quiz-status'", f"fetch({json.dumps(TALENTIA_API)} + '/quiz-status'")
    html = html.replace("fetch('/save-answers'", f"fetch({json.dumps(TALENTIA_API)} + '/save-answers'")
    html = html.replace(
        "answers: userAnswers,\n                        timeRemaining:",
        "studentId: sessionStorage.getItem('studentId') || '',\n                        answers: userAnswers,\n                        timeRemaining:",
    )
    html = html.replace("fetch('/submit-exam'", f"fetch({json.dumps(TALENTIA_API)} + '/submit-exam'")
    html = html.replace(
        "navigator.sendBeacon('/submit-exam'",
        f"navigator.sendBeacon({json.dumps(TALENTIA_API)} + '/submit-exam'",
    )
    html = html.replace(
        "answers: userAnswers,\n                studentInfo: getStudentInfo(),",
        "studentId: sessionStorage.getItem('studentId') || '',\n                answers: userAnswers,\n                studentInfo: getStudentInfo(),",
    )
    return html


def build_exam_security_js() -> str:
    js = open(os.path.join(ROOT, "static", "exam-security.js"), encoding="utf-8").read()
    js = js.replace("'/api/report-violation'", f"{json.dumps(TALENTIA_API)} + '/report-violation'")
    js = js.replace("'/api/verify-senior-passcode'", f"{json.dumps(TALENTIA_API)} + '/verify-senior-passcode'")
    return js


def build_admin_page() -> str:
    html = open(os.path.join(ROOT, "server", "src", "templates", "index.html"), encoding="utf-8").read()
    # Replace all Jinja placeholders with static defaults (populated immediately via /admin/live-feed)
    html = html.replace("{{ 'pill-on' if data.settings.exam_enabled else 'pill-off' }}", "pill-off")
    html = html.replace("{{ 'LIVE' if data.settings.exam_enabled else 'LOCKED' }}", "LOCKED")
    html = html.replace(
        "{{ 'Participants can start the quiz now.' if data.settings.exam_enabled else 'Participants wait until you enable the exam.' }}",
        "Loading live gate state...",
    )
    html = html.replace("{{ 'checked' if data.settings.exam_enabled else '' }}", "")
    html = html.replace("{{ 'pill-on' if data.settings.show_score else 'pill-off' }}", "pill-on")
    html = html.replace("{{ 'VISIBLE' if data.settings.show_score else 'HIDDEN' }}", "VISIBLE")
    html = html.replace(
        "{{ 'Students see total score & feedback on submit.' if data.settings.show_score else 'Students see thank-you screen only (scores hidden).' }}",
        "Students see total score & feedback on submit.",
    )
    html = html.replace("{{ 'checked' if data.settings.show_score else '' }}", "checked")
    html = html.replace("{{ data.stats.total_students if data and data.stats else 0 }}", "0")
    html = html.replace("{{ data.stats.highest_score if data and data.stats else 0 }}", "0")
    html = html.replace("{{ data.stats.average_score if data and data.stats else 0 }}", "0")
    html = html.replace("{{ data.stats.mobile_count if data and data.stats else 0 }} / {{ data.stats.desktop_count if data and data.stats else 0 }}", "0 / 0")
    html = html.replace("{{ data.stats.alert_count if data and data.stats else 0 }}", "0")
    html = html.replace("{{ data.alerts|length if data and data.alerts else 0 }}", "0")
    html = html.replace("{{ data.students|length if data and data.students else 0 }}", "0")
    html = html.replace(
        "let initialData = {{ data|tojson|safe }};",
        "let initialData = { students: [], alerts: [], settings: { exam_enabled: false, show_score: true }, stats: { total_students: 0, highest_score: 0, average_score: 0, total_questions: 0, mobile_count: 0, desktop_count: 0, alert_count: 0, violation_total: 0 } };",
    )
    html = html.replace(
        "let knownAlertIds = new Set({{ (data.alerts | map(attribute='id') | list) | tojson if data and data.alerts else '[]' }});",
        "let knownAlertIds = new Set();",
    )
    # Strip the 3 Jinja SSR list loops (populated dynamically via /admin/live-feed)
    html = re.sub(
        r"\{% if data and data\.alerts %\}.*?\{% else %\}(.*?)\{% endif %\}",
        r"\1",
        html,
        flags=re.S,
    )
    html = re.sub(
        r"\{% if data and data\.students %\}.*?\{% else %\}(.*?)\{% endif %\}",
        r"\1",
        html,
        flags=re.S,
    )
    # Trigger an immediate live-feed fetch on page load
    html = html.replace(
        "document.addEventListener('DOMContentLoaded', function() {",
        "document.addEventListener('DOMContentLoaded', function() {\n            if (typeof refreshLiveFeed === 'function') refreshLiveFeed();",
    )

    # Point admin API endpoints to TALENTIA_API
    html = html.replace("fetch('/api/admin/settings'", f"fetch({json.dumps(TALENTIA_API)} + '/admin/settings'")
    html = html.replace("fetch('/api/admin/live-feed'", f"fetch({json.dumps(TALENTIA_API)} + '/admin/live-feed'")
    html = html.replace("fetch('/api/admin/clear-alerts'", f"fetch({json.dumps(TALENTIA_API)} + '/admin/clear-alerts'")
    html = html.replace("fetch('/api/admin/delete-participants'", f"fetch({json.dumps(TALENTIA_API)} + '/admin/delete-participants'")
    return html


def build_poster_page() -> str:
    html = open(os.path.join(ROOT, "server", "src", "templates", "poster.html"), encoding="utf-8").read()
    html = html.replace("{{ student_public }}", "https://talentia2k26.web.app")
    html = html.replace("{{ admin_public }}", "https://talentia2k26-admin.web.app")
    html = html.replace("Campus Wi-Fi: {{ student_lan }}", "Hosted 24/7 on Firebase + Supabase")
    html = html.replace("Campus Wi-Fi: {{ admin_lan }}", "Hosted 24/7 on Firebase + Supabase")
    html = re.sub(r"\{% if tunnel_ip %\}.*?\{% endif %\}", "", html, flags=re.S)
    html = html.replace("{{ student_public|tojson }}", json.dumps("https://talentia2k26.web.app"))
    html = html.replace("{{ student_lan|tojson }}", json.dumps("https://talentia2k26.web.app"))
    return html


def main():
    ensure_clean_dir(EXAM_DIR)
    ensure_clean_dir(ADMIN_DIR)

    copy_static_files(
        os.path.join(EXAM_DIR, "static"),
        ["acharya-logo.png", "infinite-acuity-logo.png", "security.js", "init.js", "fullscreen.js"],
    )
    open(os.path.join(EXAM_DIR, "static", "exam-security.js"), "w", encoding="utf-8").write(build_exam_security_js())
    open(os.path.join(EXAM_DIR, "index.html"), "w", encoding="utf-8").write(build_exam_login())
    open(os.path.join(EXAM_DIR, "exam.html"), "w", encoding="utf-8").write(build_exam_page())
    open(os.path.join(EXAM_DIR, "restart.html"), "w", encoding="utf-8").write(
        "<!DOCTYPE html><html><head><meta charset='UTF-8'><script>"
        "sessionStorage.clear();localStorage.removeItem('examAnswers');localStorage.removeItem('lastSaveTime');"
        "window.location.replace('/');"
        "</script></head><body style='background:#050507;color:#fff;'></body></html>"
    )

    copy_static_files(os.path.join(ADMIN_DIR, "static"), ["acharya-logo.png", "infinite-acuity-logo.png"])
    open(os.path.join(ADMIN_DIR, "index.html"), "w", encoding="utf-8").write(build_admin_page())
    open(os.path.join(ADMIN_DIR, "poster.html"), "w", encoding="utf-8").write(build_poster_page())

    firebase_config = {
        "hosting": [
            {
                "target": "exam",
                "public": "hosting_exam",
                "ignore": ["firebase.json", "**/.*", "**/node_modules/**"],
                "rewrites": [
                    {"source": "/login", "destination": "/index.html"},
                    {"source": "/talentia2k26", "destination": "/index.html"},
                    {"source": "/exam", "destination": "/exam.html"},
                    {"source": "/restart", "destination": "/restart.html"},
                ],
                "headers": [
                    {
                        "source": "**/*.@(html|js)",
                        "headers": [{"key": "Cache-Control", "value": "no-store, max-age=0"}],
                    }
                ],
            },
            {
                "target": "admin",
                "public": "hosting_admin",
                "ignore": ["firebase.json", "**/.*", "**/node_modules/**"],
                "rewrites": [
                    {"source": "/admin", "destination": "/index.html"},
                    {"source": "/talentia2k26-admin", "destination": "/index.html"},
                    {"source": "/talentia2k26-poster", "destination": "/poster.html"},
                ],
                "headers": [
                    {
                        "source": "**/*.@(html|js)",
                        "headers": [{"key": "Cache-Control", "value": "no-store, max-age=0"}],
                    }
                ],
            },
        ]
    }
    open(os.path.join(ROOT, "firebase.json"), "w", encoding="utf-8").write(json.dumps(firebase_config, indent=2))
    firebaserc = {
        "projects": {"default": "exam-fa9b0"},
        "targets": {
            "exam-fa9b0": {
                "hosting": {
                    "exam": ["talentia2k26"],
                    "admin": ["talentia2k26-admin"],
                }
            }
        },
    }
    open(os.path.join(ROOT, ".firebaserc"), "w", encoding="utf-8").write(json.dumps(firebaserc, indent=2))
    print("Built hosting_exam/, hosting_admin/, firebase.json, and .firebaserc cleanly.")


if __name__ == "__main__":
    main()
