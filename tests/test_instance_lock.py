import os
import signal
import subprocess
import sys
import tempfile
import pytest
import main


def test_acquire_and_release_lock(tmp_path, monkeypatch):
    test_lock = tmp_path / ".bot.lock"
    monkeypatch.setattr(main, "LOCK_FILE", str(test_lock))

    assert not test_lock.exists()
    assert main.acquire_lock() is True
    assert test_lock.exists()
    with open(test_lock) as f:
        assert int(f.read().strip()) == os.getpid()

    # Re-acquiring from same process should work
    assert main.acquire_lock() is True

    # Release lock
    main.release_lock()
    assert not test_lock.exists()


def test_stale_nonexistent_pid(tmp_path, monkeypatch):
    test_lock = tmp_path / ".bot.lock"
    monkeypatch.setattr(main, "LOCK_FILE", str(test_lock))

    # Fake a dead PID (e.g. 9999999)
    with open(test_lock, "w") as f:
        f.write("9999999")

    assert main.acquire_lock() is True
    with open(test_lock) as f:
        assert int(f.read().strip()) == os.getpid()
    main.release_lock()


def test_suspended_process_override(tmp_path, monkeypatch):
    test_lock = tmp_path / ".bot.lock"
    monkeypatch.setattr(main, "LOCK_FILE", str(test_lock))

    # Launch a dummy python process and stop it with SIGSTOP
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        os.kill(proc.pid, signal.SIGSTOP)
        # Give kernel a fraction of a second to update state to T
        import time
        time.sleep(0.1)

        # Write this suspended PID into the lock file
        with open(test_lock, "w") as f:
            f.write(str(proc.pid))

        # acquire_lock should detect State 'T', terminate it, and acquire lock successfully
        assert main.acquire_lock() is True
        with open(test_lock) as f:
            assert int(f.read().strip()) == os.getpid()

        # Confirm the suspended proc was terminated
        try:
            proc.wait(timeout=1.0)
        except Exception:
            pass
        assert proc.returncode is not None or not main.is_bot_process_running(proc.pid)
    finally:
        try:
            proc.kill()
        except OSError:
            pass
        main.release_lock()
