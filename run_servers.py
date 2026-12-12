import sys
import subprocess
import time
import os
import signal

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

def main():
    print("=" * 60)
    print("   ProctorLite Enterprise Portal Orchestrator")
    print("=" * 60)
    print("[*] Starting ProctorLite Unified Platform on http://127.0.0.1:5000 ...")
    print("=" * 60)

    # Launch unified platform on port 5000
    student_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "5000"],
        cwd=os.path.dirname(os.path.abspath(__file__))
    )

    time.sleep(2)
    print("\n[OK] ProctorLite Platform is live and running on Port 5000:")
    print("   - Unified Platform Portal:     http://localhost:5000")
    print("     * Student Onboarding & Exam: http://localhost:5000/index.html")
    print("     * Student Dashboard:         http://localhost:5000/student_dashboard.html")
    print("     * Admin Control Center:      http://localhost:5000/admin.html")
    print("     * Owner White-Label Studio:  http://localhost:5000/owner.html")
    print("\nPress Ctrl+C to stop servers.\n")

    def signal_handler(sig, frame):
        print("\nShutting down ProctorLite servers...")
        student_proc.terminate()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        while True:
            time.sleep(1)
            if student_proc.poll() is not None:
                print(f"Platform process exited with code {student_proc.returncode}")
                break
    except KeyboardInterrupt:
        pass
    finally:
        student_proc.terminate()

if __name__ == "__main__":
    main()
