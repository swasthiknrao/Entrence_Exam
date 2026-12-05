"""Launch both Talentia 2K26 servers and custom public URLs cleanly."""

import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request


ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
ADMIN_DIR = os.path.join(ROOT_DIR, 'server', 'src')


def get_lan_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(('8.8.8.8', 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return '127.0.0.1'


def get_public_ip() -> str:
    for url in ('https://api.ipify.org', 'https://loca.lt/mytunnelpassword'):
        try:
            with urllib.request.urlopen(url, timeout=4) as resp:
                return resp.read().decode('utf-8', errors='ignore').strip()
        except Exception:
            continue
    return ''


def wait_http_ready(url: str, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.35)
    return False


def start_tunnel(lt_exe: str, port: int, subdomain: str) -> subprocess.Popen:
    if os.name == 'nt':
        cmd = ['cmd', '/c', 'lt', '--port', str(port), '--subdomain', subdomain]
    else:
        cmd = [lt_exe, '--port', str(port), '--subdomain', subdomain]
    return subprocess.Popen(
        cmd,
        cwd=ROOT_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def main():
    lan_ip = get_lan_ip()
    public_ip = get_public_ip()

    env = os.environ.copy()
    env['TALENTIA_EXAM_URL'] = 'https://talentia2k26.loca.lt'
    env['TALENTIA_ADMIN_URL'] = 'https://talentia2k26-admin.loca.lt'
    env['TALENTIA_PUBLIC_IP'] = public_ip

    print('Starting Talentia 2K26 Student Portal (port 5000) & Admin Console (port 5001)...')
    student_proc = subprocess.Popen([sys.executable, 'app.py'], cwd=ROOT_DIR, env=env)
    admin_proc = subprocess.Popen([sys.executable, 'app.py'], cwd=ADMIN_DIR, env=env)

    procs = [student_proc, admin_proc]

    def shutdown(*_args):
        print('\nStopping Talentia 2K26 servers and tunnels...')
        for p in procs:
            if p and p.poll() is None:
                try:
                    p.terminate()
                except Exception:
                    pass
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    if not wait_http_ready('http://127.0.0.1:5000/health', 18) or not wait_http_ready('http://127.0.0.1:5001/health', 18):
        print('Warning: one of the local servers took longer to start.')

    lt_exe = shutil.which('lt') or shutil.which('lt.cmd') or shutil.which('lt.ps1')
    exam_tunnel = None
    admin_tunnel = None
    exam_url = f'http://{lan_ip}:5000'
    admin_url = f'http://{lan_ip}:5001/admin'

    if lt_exe:
        exam_tunnel = start_tunnel(lt_exe, 5000, 'talentia2k26')
        admin_tunnel = start_tunnel(lt_exe, 5001, 'talentia2k26-admin')
        procs.extend([exam_tunnel, admin_tunnel])

        def read_url(proc: subprocess.Popen) -> str:
            deadline = time.time() + 10
            while time.time() < deadline and proc.poll() is None:
                line = proc.stdout.readline() if proc.stdout else ''
                if 'your url is:' in line.lower():
                    return line.split('is:', 1)[1].strip()
            return ''

        found_exam = read_url(exam_tunnel)
        found_admin = read_url(admin_tunnel)
        if found_exam:
            exam_url = found_exam
        if found_admin:
            admin_url = found_admin

    print('\n' + '=' * 62)
    print(' TALENTIA 2K26 — LIVE HOSTING URLS')
    print('=' * 62)
    print(f' Student Exam URL  : {exam_url}')
    print(f' Admin Console URL : {admin_url}')
    print(f' Projector Poster  : http://{lan_ip}:5001/talentia2k26-poster')
    print(f' Campus Wi-Fi Exam : http://{lan_ip}:5000')
    print(f' Campus Wi-Fi Admin: http://{lan_ip}:5001/admin')
    if public_ip:
        print(f' Tunnel Passcode   : {public_ip}')
    print('=' * 62 + '\nPress Ctrl+C to stop.\n', flush=True)

    while True:
        time.sleep(2)
        if student_proc.poll() is not None or admin_proc.poll() is not None:
            shutdown()
        if exam_tunnel and exam_tunnel.poll() is not None and lt_exe:
            exam_tunnel = start_tunnel(lt_exe, 5000, 'talentia2k26')
            procs.append(exam_tunnel)
        if admin_tunnel and admin_tunnel.poll() is not None and lt_exe:
            admin_tunnel = start_tunnel(lt_exe, 5001, 'talentia2k26-admin')
            procs.append(admin_tunnel)


if __name__ == '__main__':
    main()
