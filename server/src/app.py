from flask import Flask, render_template, jsonify, session, redirect, url_for, send_from_directory, request
import os
import sys
from pathlib import Path
from datetime import datetime
import json

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from firebase_config import get_firestore_client, get_quiz_settings, update_quiz_settings

app = Flask(
    __name__,
    template_folder=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates')
)
app.secret_key = 'your-secret-key-here'

# Initialize Firebase
try:
    db = get_firestore_client()
    print("Firebase initialized successfully")
except Exception as e:
    print(f"Error initializing Firebase: {e}")
    raise e

@app.route('/static/<path:filename>')
def serve_static(filename):
    local_static = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')
    static_dir = local_static if os.path.isdir(local_static) else str(ROOT_DIR / 'static')
    return send_from_directory(static_dir, filename)

@app.route('/')
def index():
    return redirect(url_for('admin_dashboard'))

@app.route('/debug/data')
def debug_data():
    try:
        students_ref = db.collection('students')
        students = students_ref.get()
        data = []
        for student in students:
            student_data = student.to_dict()
            student_data['id'] = student.id
            data.append(student_data)
        return jsonify({
            'success': True,
            'count': len(data),
            'data': data
        })
    except Exception as e:
        print(f"Debug data error: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e),
            'error_type': type(e).__name__
        })

def _build_dashboard_payload():
    """Fetch participants, device stats, security alerts, and quiz toggles from Firestore."""
    students = db.collection('students').get()
    settings = get_quiz_settings(db)

    students_data = []
    total_students = 0
    highest_score = 0
    total_score_sum = 0
    total_questions_overall = 0
    mobile_count = 0
    desktop_count = 0
    violation_total = 0

    for student in students:
        data = student.to_dict() or {}
        scores = data.get('scores', {}) or {}
        section_scores = {}
        question_details = {}

        for section, section_data in scores.items():
            if isinstance(section_data, dict):
                section_total = section_data.get('total_questions', 0)
                section_score = section_data.get('marks', 0)
                if isinstance(section_score, (int, float)):
                    normalized_section_score = round((section_score / section_total * 100) if section_total > 0 else 0)
                    section_scores[section] = {
                        'raw_score': section_score,
                        'total': section_total,
                        'normalized_score': normalized_section_score
                    }
                    if 'debug' in section_data:
                        questions = [
                            {
                                'question': q.get('question', ''),
                                'student_answer': q.get('student', ''),
                                'correct_answer': q.get('correct', ''),
                                'is_correct': q.get('match', False)
                            }
                            for q in section_data['debug']
                        ]
                        question_details[section] = {
                            'questions': questions,
                            'total': section_total
                        }

        raw_score = data.get('total_score')
        if raw_score is None:
            raw_score = sum(
                section_data.get('marks', 0)
                for section_data in scores.values()
                if isinstance(section_data, dict)
            )
        total_questions = data.get('total_questions') or sum(
            section_data.get('total_questions', 0)
            for section_data in scores.values()
            if isinstance(section_data, dict)
        )
        total_questions_overall = max(total_questions_overall, total_questions or 0)
        percentage = round((raw_score / total_questions) * 100) if total_questions else 0

        device_type = data.get('device_type') or 'Laptop / Desktop'
        device_detail = data.get('device_detail') or ''
        if device_type in ('Mobile', 'Tablet'):
            mobile_count += 1
        else:
            desktop_count += 1

        violations = int(data.get('violations') or 0)
        if violations > 0:
            violation_total += violations

        total_students += 1
        highest_score = max(highest_score, raw_score)
        total_score_sum += raw_score

        students_data.append({
            'id': student.id,
            'name': data.get('name', 'Unknown'),
            'student_class': data.get('course') or data.get('studentClass') or data.get('class') or data.get('stream', ''),
            'augs_id': data.get('auid') or data.get('augsId') or data.get('augs_id') or data.get('mobile', ''),
            'section': data.get('section') or data.get('puCollege', ''),
            'device_type': device_type,
            'device_detail': device_detail,
            'status': data.get('status') or ('submitted' if data.get('completion_time') else 'in_progress'),
            'violations': violations,
            'last_violation': data.get('last_violation', ''),
            'violation_logs': data.get('violation_logs', []),
            'exam_date': data.get('exam_date', ''),
            'completion_time': data.get('completion_time', ''),
            'raw_score': raw_score,
            'total_score': raw_score,
            'percentage': percentage,
            'section_scores': section_scores,
            'question_details': question_details,
            'total_questions': total_questions
        })

    alerts_raw = db.collection('security_alerts').get()
    alerts = []
    for alert in alerts_raw:
        a = alert.to_dict() or {}
        a['id'] = alert.id
        alerts.append(a)
    alerts.sort(key=lambda x: x.get('timestamp', ''), reverse=True)

    average_score = round(total_score_sum / total_students, 1) if total_students > 0 else 0

    return {
        'students': students_data,
        'alerts': alerts[:50],
        'settings': settings,
        'stats': {
            'total_students': total_students,
            'highest_score': highest_score,
            'average_score': average_score,
            'total_questions': total_questions_overall,
            'mobile_count': mobile_count,
            'desktop_count': desktop_count,
            'alert_count': len(alerts),
            'violation_total': violation_total,
        }
    }


@app.route('/api/admin/settings', methods=['GET', 'POST'])
def admin_settings():
    try:
        if request.method == 'POST':
            body = request.get_json(silent=True) or {}
            updated = update_quiz_settings(db, body)
            return jsonify({'success': True, 'settings': updated})
        return jsonify({'success': True, 'settings': get_quiz_settings(db)})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/admin/live-feed')
def admin_live_feed():
    try:
        payload = _build_dashboard_payload()
        return jsonify({'success': True, **payload})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/admin/clear-alerts', methods=['POST'])
def clear_alerts():
    try:
        for alert in db.collection('security_alerts').get():
            db.collection('security_alerts').document(alert.id).delete()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/admin/delete-participants', methods=['POST'])
def delete_participants():
    try:
        body = request.get_json(silent=True) or {}
        mode = body.get('mode', 'selected')
        ids = [str(i).strip() for i in (body.get('ids') or []) if str(i).strip()]

        deleted_count = 0
        if mode == 'all':
            for stu in db.collection('students').get():
                db.collection('students').document(stu.id).delete()
                deleted_count += 1
            for alert in db.collection('security_alerts').get():
                db.collection('security_alerts').document(alert.id).delete()
        else:
            if not ids:
                return jsonify({'success': False, 'error': 'No participants selected'}), 400
            id_set = set(ids)
            for doc_id in id_set:
                db.collection('students').document(doc_id).delete()
                deleted_count += 1
            for alert in db.collection('security_alerts').get():
                a_data = alert.to_dict() or {}
                if a_data.get('student_id') in id_set:
                    db.collection('security_alerts').document(alert.id).delete()

        return jsonify({'success': True, 'deleted_count': deleted_count})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/admin')
def admin_dashboard():
    try:
        template_data = _build_dashboard_payload()
        return render_template('index.html', data=template_data)
    except Exception as e:
        print(f"\n!!! Error in admin_dashboard !!! {type(e).__name__}: {e}")
        return render_template('index.html', data={
            'students': [],
            'alerts': [],
            'settings': {'exam_enabled': False, 'show_score': True},
            'stats': {
                'total_students': 0,
                'highest_score': 0,
                'average_score': 0,
                'total_questions': 0,
                'mobile_count': 0,
                'desktop_count': 0,
                'alert_count': 0,
                'violation_total': 0,
            }
        })

if __name__ == '__main__':
    import signal
    import socket

    _gate_closed_on_exit = False

    def _close_gate_on_admin_exit(*_args):
        global _gate_closed_on_exit
        if _gate_closed_on_exit:
            return
        _gate_closed_on_exit = True
        try:
            update_quiz_settings(db, {'exam_enabled': False})
            print("Admin stopped -> Exam Gate set to LOCKED (active quizzes will auto-save & close).")
        except Exception:
            pass

    if os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, lambda *_a: (_close_gate_on_admin_exit(), sys.exit(0)))
            except Exception:
                pass

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        lan_ip = '127.0.0.1'
    print(f"Admin Dashboard running on Wi-Fi: http://{lan_ip}:5001/admin")
    try:
        app.run(host='0.0.0.0', port=5001, debug=True)
    finally:
        if os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
            _close_gate_on_admin_exit()