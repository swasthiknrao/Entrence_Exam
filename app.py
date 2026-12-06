from flask import Flask, render_template, jsonify, session, redirect, url_for, send_from_directory, request, make_response
from werkzeug.middleware.proxy_fix import ProxyFix
import pandas as pd
import os
import re
from datetime import datetime
import json
from firebase_config import get_firestore_client, get_quiz_settings

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'talentia2k26-aigs-infinite-acuity-secret')
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

# Initialize Firebase
db = get_firestore_client()


def detect_device_info(user_agent: str, client_type: str = '', client_detail: str = '') -> tuple[str, str]:
    """Identify device category (Mobile / Tablet / Laptop) and OS/browser label."""
    ua = (user_agent or '').lower()
    if client_type in ('Mobile', 'Tablet', 'Laptop / Desktop'):
        device_type = client_type
    elif any(tok in ua for tok in ('ipad', 'tablet', 'playbook', 'silk')):
        device_type = 'Tablet'
    elif any(tok in ua for tok in ('mobi', 'android', 'iphone', 'ipod', 'windows phone')):
        device_type = 'Mobile'
    else:
        device_type = 'Laptop / Desktop'

    if client_detail:
        return device_type, client_detail

    if 'android' in ua:
        os_name = 'Android'
    elif 'iphone' in ua or 'ipad' in ua or 'ios' in ua:
        os_name = 'iOS'
    elif 'windows' in ua:
        os_name = 'Windows'
    elif 'mac os' in ua or 'macintosh' in ua:
        os_name = 'macOS'
    elif 'linux' in ua:
        os_name = 'Linux'
    else:
        os_name = 'Unknown OS'

    if 'edg' in ua:
        browser = 'Edge'
    elif 'chrome' in ua and 'chromium' not in ua:
        browser = 'Chrome'
    elif 'safari' in ua and 'chrome' not in ua:
        browser = 'Safari'
    elif 'firefox' in ua:
        browser = 'Firefox'
    else:
        browser = 'Browser'

    return device_type, f"{os_name} · {browser}"

# Add route to serve static files
@app.route('/static/<path:filename>')
def serve_static(filename):
    return send_from_directory('static', filename)

@app.route('/')
@app.route('/talentia2k26')
def index():
    return redirect(url_for('login'))


@app.route('/health')
def health():
    return jsonify({'status': 'ok', 'service': 'talentia2k26'})

@app.after_request
def add_no_cache_headers(response):
    """Prevent browser bfcache from restoring the quiz page or caching security scripts."""
    if request.endpoint in ('exam', 'login', 'restart', 'get_questions', 'serve_static', 'static'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0, private'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response


@app.route('/restart')
def restart():
    """Clear current participant session and return to login for a fresh session."""
    session.clear()
    return redirect(url_for('login'))


AUID_PATTERN = re.compile(r'^AGS[A-Z0-9]{3}MCA[A-Z0-9]{3}$')


def _normalize_auid(raw_auid: str) -> str:
    return (raw_auid or '').strip().upper()


def _is_auid_taken(auid: str) -> bool:
    """Return True if a student record with this AUID already exists in Firestore."""
    target = _normalize_auid(auid)
    if not target:
        return False
    try:
        for doc in db.collection('students').get():
            data = doc.to_dict() or {}
            existing = _normalize_auid(data.get('auid') or data.get('augsId') or '')
            if existing == target:
                return True
    except Exception as exc:
        print(f"Error checking AUID uniqueness: {exc}")
    return False


@app.route('/api/check-auid')
def check_auid():
    raw = request.args.get('auid', '')
    auid = _normalize_auid(raw)
    valid_format = bool(AUID_PATTERN.match(auid))
    available = (not _is_auid_taken(auid)) if valid_format else False
    return jsonify({
        'auid': auid,
        'valid_format': valid_format,
        'available': available
    })


@app.route('/api/verify-senior-passcode', methods=['POST'])
def verify_senior_passcode():
    data = request.get_json(silent=True) or {}
    entered = str(data.get('passcode', '')).strip()
    settings = get_quiz_settings(db)
    expected = str(settings.get('senior_passcode', '2626')).strip()
    if not entered or entered != expected:
        return jsonify({'success': False, 'error': 'Incorrect senior passcode.'}), 403
    student_id = data.get('studentId') or session.get('student_id')
    if student_id:
        try:
            db.collection('students').document(student_id).update({
                'violations': 0,
                'status': 'in_progress',
            })
        except Exception:
            pass
    return jsonify({'success': True})


@app.route('/api/quiz-status')
def quiz_status():
    settings = get_quiz_settings(db)
    return jsonify({
        'exam_enabled': settings['exam_enabled'],
        'show_score': settings['show_score']
    })

@app.route('/login')
def login():
    excel_data = read_excel_data()
    settings = get_quiz_settings(db)
    return render_template('login.html', 
                         sections=excel_data['sections'],
                         duration=excel_data['duration'],
                         exam_enabled=settings['exam_enabled'],
                         error=request.args.get('error', ''),
                         year=datetime.now().year)

# Add new route to handle login form submission
@app.route('/submit-login', methods=['POST'])
def submit_login():
    try:
        settings = get_quiz_settings(db)
        if not settings['exam_enabled']:
            return redirect(url_for('login', error='Exam is currently locked by the host. Please wait until it starts.'))

        full_name = (request.form.get('name') or '').strip()
        course = (request.form.get('studentClass') or '').strip().upper()
        section = (request.form.get('section') or '').strip().upper()
        auid = _normalize_auid(request.form.get('augsId') or request.form.get('auid') or '')

        if len(full_name) < 2:
            return redirect(url_for('login', error='Please enter your full name.'))
        if course != 'MCA':
            return redirect(url_for('login', error='Course must be MCA.'))
        if section not in ('A', 'B'):
            return redirect(url_for('login', error='Section must be A or B.'))
        if not AUID_PATTERN.match(auid):
            return redirect(url_for('login', error='AUID must be 12 characters matching AGSxxxMCAxxx.'))
        if _is_auid_taken(auid):
            return redirect(url_for('login', error=f'AUID {auid} is already registered. Each AUID can only enter once.'))

        # Get sections from Excel
        excel_data = read_excel_data()
        sections = excel_data['sections']
        
        # Calculate total sum of all questions
        total_sum = sum(sections.values())
        
        # Initialize scores structure with correct total questions from Excel
        initial_scores = {}
        for section_name, total_questions in sections.items():
            initial_scores[section_name] = {
                'correct_answers': 0,
                'total_questions': total_questions,  # Use the actual count from Excel
                'marks': 0
            }

        device_type, device_detail = detect_device_info(
            request.headers.get('User-Agent', ''),
            request.form.get('deviceType', '').strip(),
            request.form.get('deviceDetail', '').strip()
        )

        student_data = {
            'name': full_name,
            'studentClass': 'MCA',
            'course': 'MCA',
            'auid': auid,
            'augsId': auid,
            'section': section,
            'device_type': device_type,
            'device_detail': device_detail,
            'status': 'in_progress',
            'violations': 0,
            'violation_logs': [],
            'exam_date': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            'scores': initial_scores,  # Initialize with correct totals from Excel
            'total_questions': total_sum  # Add total sum of all questions
        }
        
        # Create document reference and store in session before writing to Firebase
        student_ref = db.collection('students').document()
        student_id = student_ref.id
        session['student_id'] = student_id
        session['student_data'] = student_data
        session['firebase_saved'] = False
        session['exam_submitted'] = False

        try:
            student_ref.set(student_data)
            session['firebase_saved'] = True
        except Exception as db_err:
            print(f"Error saving login to Firebase: {str(db_err)}")

        # Redirect to exam page
        return redirect(url_for('exam'))
    except Exception as e:
        print(f"Error in submit_login: {str(e)}")
        # If there's an error, still redirect to exam
        # The client-side has already saved data in sessionStorage
        return redirect(url_for('exam'))

def truncate_text(text, max_length=400):
    if pd.isna(text):
        return ''
    if isinstance(text, bool):
        text = str(text)
    elif isinstance(text, (int, float)):
        if isinstance(text, float) and text.is_integer():
            text = str(int(text))
        else:
            text = str(text)
    elif not isinstance(text, str):
        text = str(text)
    return (text[:max_length] + '...') if len(text) > max_length else text

def load_questions():
    questions = {}
    if os.path.exists('exam_questions.xlsx'):
        excel_file = pd.ExcelFile('exam_questions.xlsx')
        for sheet_name in excel_file.sheet_names:
            df = pd.read_excel(excel_file, sheet_name=sheet_name)
            # Remove any empty rows
            df = df.dropna(how='all')
            # Preserve full questions (including code snippets) and clean options
            if not df.empty:
                if 'Question' in df.columns:
                    df['Question'] = df['Question'].apply(lambda x: '' if pd.isna(x) else str(x))
                for col in ['Option A', 'Option B', 'Option C', 'Option D']:
                    if col in df.columns:
                        df[col] = df[col].apply(lambda x: truncate_text(x, 400))
                
                # Reset the index before shuffling to capture original order
                df = df.reset_index(drop=True)
                df['original_id'] = df.index.astype(str)  # use the original row index as a stable id
                
                # Shuffle the dataframe rows
                df = df.sample(frac=1).reset_index(drop=True)
                
                # Add question numbers after shuffling for display purposes
                questions_list = df.fillna('').to_dict('records')
                for i, q in enumerate(questions_list, 1):
                    q['question_number'] = i
                
                questions[sheet_name] = questions_list
    return questions

def read_excel_data():
    try:
        if not os.path.exists('exam_questions.xlsx'):
            print("Excel file not found")
            return {
                'sections': {},
                'duration': None,
                'total_questions': 0
            }
            
        # Read the Excel file
        xls = pd.ExcelFile('exam_questions.xlsx')
        sections = {}
        duration = None
        total_questions = 0
        
        # First try to get total questions from TotalQuestions sheet
        if 'TotalQuestions' in xls.sheet_names:
            try:
                total_df = pd.read_excel(xls, sheet_name='TotalQuestions')
                if 'Total' in total_df.columns:
                    total_questions = int(total_df['Total'].iloc[0])
                    print(f"Found total questions: {total_questions} from TotalQuestions sheet")
            except Exception as e:
                print(f"Error reading TotalQuestions sheet: {str(e)}")
        
        # Process each sheet
        for sheet_name in xls.sheet_names:
            if sheet_name == 'TotalQuestions':  # Skip the TotalQuestions sheet
                continue
                
            df = pd.read_excel(xls, sheet_name=sheet_name)
            print(f"Reading sheet: {sheet_name}")
            
            # Clean column names - strip whitespace and handle case
            df.columns = [str(col).strip() for col in df.columns]
            print(f"Columns found: {list(df.columns)}")
            
            # Count questions in this sheet - only if Question column exists
            if 'Question' in df.columns:
                valid_rows = df[df['Question'].notna()]
                question_count = len(valid_rows)
                
                if question_count > 0:
                    sections[sheet_name] = question_count
                    print(f"Found {question_count} questions in {sheet_name}")
                    
                    # Look for duration in any column
                    for col in df.columns:
                        if col == 'Duration':  # Exact match only
                            try:
                                # Look for numeric values in this column
                                duration_values = df[col].apply(lambda x: pd.to_numeric(x, errors='coerce')).dropna()
                                if not duration_values.empty:
                                    first_value = duration_values.iloc[0]
                                    if pd.notnull(first_value) and 0 < first_value <= 180:
                                        duration = int(first_value)
                                        print(f"Found duration: {duration} in column {col}")
                                        break
                            except Exception as e:
                                print(f"Error reading duration from column {col}: {str(e)}")
                                continue
        
        print(f"Final duration: {duration}")
        print(f"Final sections: {sections}")
        print(f"Total questions: {total_questions}")
        
        return {
            'sections': sections,
            'duration': duration,
            'total_questions': total_questions
        }
    except Exception as e:
        print(f"Error reading Excel file: {str(e)}")
        return {
            'sections': {},
            'duration': None,
            'total_questions': 0
        }

@app.route('/exam')
def exam():
    settings = get_quiz_settings(db)
    if not settings['exam_enabled'] or session.get('exam_submitted') or not session.get('student_id'):
        return redirect(url_for('login'))

    current_date = datetime.now().strftime("%B %d, %Y")
    questions = load_questions()
    if not questions:
        questions = {}
    
    excel_data = read_excel_data()
    
    return render_template('index.html', 
                         questions=questions,
                         current_date=current_date,
                         show_score=settings['show_score'],
                         duration=excel_data['duration'])

@app.route('/api/questions')
def get_questions():
    settings = get_quiz_settings(db)
    if not settings['exam_enabled']:
        return jsonify({'error': 'Quiz has not been enabled by the admin yet'}), 403
    questions = load_questions()
    return jsonify(questions)

@app.route('/api/report-violation', methods=['POST'])
def report_violation():
    try:
        data = request.get_json(silent=True) or {}
        student_id = session.get('student_id')
        student_info = data.get('studentInfo') or session.get('student_data') or {}
        reason = data.get('reason', 'Tab or window switch detected')
        warning_count = int(data.get('warningCount', 1))
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        device_type, device_detail = detect_device_info(
            request.headers.get('User-Agent', ''),
            data.get('deviceType', ''),
            data.get('deviceDetail', '')
        )

        alert_payload = {
            'student_id': student_id or '',
            'name': student_info.get('name', 'Unknown'),
            'studentClass': student_info.get('studentClass', ''),
            'augsId': student_info.get('augsId', ''),
            'section': student_info.get('section', ''),
            'reason': reason,
            'warning_count': warning_count,
            'device_type': device_type,
            'device_detail': device_detail,
            'timestamp': timestamp,
        }

        try:
            db.collection('security_alerts').document().set(alert_payload)
        except Exception as alert_err:
            print(f"Error logging security alert: {alert_err}")

        if student_id:
            try:
                student_ref = db.collection('students').document(student_id)
                doc = student_ref.get()
                existing_logs = []
                if getattr(doc, 'exists', False):
                    existing_logs = (doc.to_dict() or {}).get('violation_logs', []) or []
                existing_logs.append({
                    'reason': reason,
                    'warning_count': warning_count,
                    'timestamp': timestamp,
                    'device_type': device_type,
                })
                student_ref.update({
                    'violations': warning_count,
                    'last_violation': reason,
                    'last_violation_time': timestamp,
                    'violation_logs': existing_logs[-20:],
                    'device_type': device_type,
                    'device_detail': device_detail,
                })
            except Exception as stu_err:
                print(f"Error updating student violation: {stu_err}")

        return jsonify({'success': True})
    except Exception as e:
        print(f"Error in report_violation: {str(e)}")
        return jsonify({'error': 'Failed to record violation'}), 500

@app.route('/save-answers', methods=['POST'])
def save_answers():
    try:
        data = request.get_json(silent=True) or {}
        student_id = session.get('student_id')
        answers = data.get('answers', {})

        if student_id:
            try:
                student_ref = db.collection('students').document(student_id)
                student_ref.update({
                    'in_progress_answers': answers,
                    'last_saved': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    'current_section': data.get('currentSection', ''),
                    'time_remaining': data.get('timeRemaining', '')
                })
                return jsonify({'success': True, 'saved_to_cloud': True})
            except Exception as db_err:
                print(f"Auto-save warning: {str(db_err)}")
                return jsonify({'success': True, 'saved_to_cloud': False, 'warning': str(db_err)})

        return jsonify({'success': True, 'saved_to_cloud': False})
    except Exception as e:
        print(f"Error in save_answers: {str(e)}")
        return jsonify({'error': 'Failed to save answers'}), 500

@app.route('/submit-exam', methods=['POST'])
def submit_exam():
    try:
        data = request.get_json(silent=True) or {}
        student_id = session.get('student_id')
        student_info = data.get('studentInfo') or session.get('student_data') or {}

        if not student_id:
            if not student_info.get('name'):
                return jsonify({'error': 'No student session found'}), 400
            student_ref = db.collection('students').document()
            student_id = student_ref.id
            session['student_id'] = student_id
            session['firebase_saved'] = False
        else:
            student_ref = db.collection('students').document(student_id)

        # Get student answers and completion time
        answers = data.get('answers', {})
        completion_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Get the questions for scoring and section counts from Excel
        questions = load_questions()
        excel_data = read_excel_data()
        section_counts = excel_data['sections']
        
        # Calculate total sum of all questions
        total_sum = sum(section_counts.values())
        
        # Initialize scores structure
        scores = {}
        question_details = {}

        # Process each section from Excel so unanswered sections still score 0 cleanly
        for section_name, total_questions in section_counts.items():
            section_answers = answers.get(section_name, {}) or {}
            section_questions = questions.get(section_name, [])

            # Initialize section scores with correct total from Excel
            scores[section_name] = {
                'correct_answers': 0,
                'total_questions': total_questions,
                'marks': 0,
                'debug': []
            }

            # Process each question in the section
            for q in section_questions:
                q_num = str(q.get('original_id', ''))
                student_answer = section_answers.get(q_num)
                correct_answer = q.get('Correct Answer')

                # Create debug entry
                debug_entry = {
                    'q_num': q_num,
                    'question': q.get('Question', ''),
                    'correct': correct_answer,
                    'student': student_answer,
                    'match': False
                }

                # Check if answer is correct
                if (
                    student_answer
                    and correct_answer
                    and str(student_answer).strip().upper() == str(correct_answer).strip().upper()
                ):
                    scores[section_name]['correct_answers'] += 1
                    scores[section_name]['marks'] += 1
                    debug_entry['match'] = True

                scores[section_name]['debug'].append(debug_entry)

        total_score = sum(s['marks'] for s in scores.values())
        percentage = round((total_score / total_sum) * 100) if total_sum > 0 else 0
        section_summary = {
            sec: {
                'correct': s['marks'],
                'total': s['total_questions'],
                'percentage': round((s['marks'] / s['total_questions']) * 100) if s['total_questions'] > 0 else 0
            }
            for sec, s in scores.items()
        }

        submission_type = data.get('submissionType', 'manual')
        device_type, device_detail = detect_device_info(
            request.headers.get('User-Agent', ''),
            data.get('deviceType', '') or student_info.get('deviceType', '') or student_info.get('device_type', ''),
            data.get('deviceDetail', '') or student_info.get('deviceDetail', '') or student_info.get('device_detail', '')
        )

        # Update or create student document in Firebase
        update_payload = {
            'completion_time': completion_time,
            'scores': scores,
            'total_score': total_score,
            'percentage': percentage,
            'submission_type': submission_type,
            'status': 'auto_submitted' if submission_type != 'manual' else 'submitted',
            'violations': data.get('violations', 0),
            'device_type': device_type,
            'device_detail': device_detail,
            'question_details': question_details,
            'total_questions': total_sum
        }
        if session.get('firebase_saved'):
            student_ref.update(update_payload)
        else:
            full_payload = {
                'name': student_info.get('name', ''),
                'studentClass': student_info.get('studentClass', ''),
                'augsId': student_info.get('augsId', ''),
                'section': student_info.get('section', ''),
                'exam_date': student_info.get('exam_date', completion_time),
                **update_payload
            }
            student_ref.set(full_payload)
            session['firebase_saved'] = True

        settings = get_quiz_settings(db)
        show_score = settings['show_score']

        response_payload = {
            'success': True,
            'student_id': student_id,
            'show_score': show_score,
        }
        if show_score:
            response_payload.update({
                'total_score': total_score,
                'total_questions': total_sum,
                'percentage': percentage,
                'section_scores': section_summary
            })

        session['exam_submitted'] = True
        return jsonify(response_payload)
    except PermissionError as e:
        print(f"Firestore permission error submitting exam: {str(e)}")
        return jsonify({'error': str(e)}), 403
    except Exception as e:
        print(f"Error submitting exam: {str(e)}")
        return jsonify({'error': 'Failed to submit exam'}), 500

# Add a debug route to test score calculation
@app.route('/debug/test-scoring')
def debug_test_scoring():
    # Create a test set of answers
    test_answers = {
        "Java": {
            "1": "A",
            "2": "A",
            "3": "A",
            "4": "A",
            "5": "A"
        }
    }
    
    # Get questions and correct answers
    questions = load_questions()
    
    # Debug information
    debug_info = {
        "test_answers": test_answers,
        "comparison": []
    }
    
    # For each section, compare answers
    for section, section_questions in questions.items():
        if section in test_answers:
            section_debug = {
                "section": section,
                "questions": []
            }
            
            for q in section_questions:
                question_num = q['question_number']
                q_num_str = str(question_num)
                student_answer = test_answers.get(section, {}).get(q_num_str)
                correct_answer = q.get('Correct Answer')
                
                # Match check
                is_match = False
                if student_answer and correct_answer:
                    is_match = student_answer.upper() == correct_answer.upper()
                
                section_debug["questions"].append({
                    "question_number": question_num,
                    "student_answer": student_answer,
                    "correct_answer": correct_answer,
                    "is_match": is_match,
                    "student_answer_upper": student_answer.upper() if student_answer else None,
                    "correct_answer_upper": correct_answer.upper() if correct_answer else None
                })
            
            debug_info["comparison"].append(section_debug)
    
    # Calculate scores
    scores = calculate_scores(test_answers)
    debug_info["calculated_scores"] = scores
    
    return jsonify(debug_info)

if __name__ == '__main__':
    import socket
    port = int(os.environ.get('PORT', 5000))
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        lan_ip = '127.0.0.1'
    print(f"Talentia 2K26 Quiz Portal running on Wi-Fi: http://{lan_ip}:{port}")
    app.run(host='0.0.0.0', port=port, threaded=True)