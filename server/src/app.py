from flask import Flask, render_template, jsonify, session, redirect, url_for, send_from_directory, request
from werkzeug.middleware.proxy_fix import ProxyFix
import os
import sys
from pathlib import Path
from datetime import datetime
import json

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from firebase_config import get_firestore_client, get_quiz_settings, update_quiz_settings

ROOT_STATIC_DIR = str(ROOT_DIR / 'static')

app = Flask(
    __name__,
    template_folder=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates'),
    static_folder=ROOT_STATIC_DIR,
    static_url_path='/static'
)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'talentia2k26-admin-aigs-secret')

# Initialize Firebase
try:
    db = get_firestore_client()
    print("Firebase initialized successfully")
except Exception as e:
    print(f"Error initializing Firebase: {e}")
    raise e

@app.route('/')
@app.route('/talentia2k26-admin')
def index():
    return redirect(url_for('admin_dashboard'))


@app.route('/health')
def health():
    return jsonify({'status': 'ok', 'service': 'talentia2k26-admin'})


@app.route('/talentia2k26-poster')
def talentia_poster():
    """Projector-friendly QR & live URL showcase for Talentia 2K26."""
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        lan_ip = '127.0.0.1'

    student_public = os.environ.get('TALENTIA_EXAM_URL', 'https://talentia2k26.loca.lt')
    admin_public = os.environ.get('TALENTIA_ADMIN_URL', 'https://talentia2k26-admin.loca.lt')
    tunnel_ip = os.environ.get('TALENTIA_PUBLIC_IP', '')
    return render_template(
        'poster.html',
        student_public=student_public,
        admin_public=admin_public,
        student_lan=f'http://{lan_ip}:5000',
        admin_lan=f'http://{lan_ip}:5001/admin',
        tunnel_ip=tunnel_ip,
    )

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
    import socket

    port = int(os.environ.get('PORT', 5001))
    use_debug = os.environ.get('FLASK_DEBUG', '0') == '1'
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        lan_ip = '127.0.0.1'
    print(f"Talentia 2K26 Admin Console running on Wi-Fi: http://{lan_ip}:{port}/admin")
    app.run(host='0.0.0.0', port=port, debug=use_debug, threaded=True)