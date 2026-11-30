import os
import sys
import shutil
import atexit
import logging
import subprocess

logger = logging.getLogger("LinkedInBot")


class SleepInhibitor:
    """
    Prevents the operating system from entering idle sleep, standby, or suspension
    while the LinkedIn bot is actively executing.

    Supports:
    - Linux: systemd-inhibit (inhibits 'idle' and 'sleep')
    - macOS: caffeinate (-d -i -m -s)
    - Windows: SetThreadExecutionState (ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
    """

    def __init__(self, reason: str = "LinkedIn Automation Bot is active"):
        self.reason = reason
        self.proc = None
        self._active = False
        atexit.register(self.stop)

    def start(self) -> bool:
        """Activates sleep inhibition for the current operating system."""
        if self._active:
            return True

        platform = sys.platform

        # 1. Linux Support (systemd-inhibit)
        if platform.startswith("linux"):
            inhibitor_bin = shutil.which("systemd-inhibit")
            if inhibitor_bin:
                try:
                    # Clean up any orphaned LinkedInBot inhibitors left behind by prior ungraceful exits
                    try:
                        subprocess.run(
                            ["pkill", "-f", "systemd-inhibit.*--who=LinkedInBot"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                    except Exception:
                        pass

                    self.proc = subprocess.Popen(
                        [
                            inhibitor_bin,
                            "--what=idle:sleep:handle-lid-switch",
                            f"--why={self.reason}",
                            "--who=LinkedInBot",
                            "sleep",
                            "infinity",
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    self._active = True
                    logger.info("✓ System sleep inhibition active (systemd-inhibit: preventing idle, sleep, and lid-close suspension)")
                    return True
                except Exception as e:
                    logger.debug(f"Failed to launch systemd-inhibit: {e}")

        # 2. macOS Support (caffeinate)
        elif platform == "darwin":
            caffeinate_bin = shutil.which("caffeinate")
            if caffeinate_bin:
                try:
                    # -d (prevent display sleep), -i (prevent idle sleep), -m (prevent disk idle), -s (prevent system sleep)
                    self.proc = subprocess.Popen(
                        [caffeinate_bin, "-d", "-i", "-m", "-s"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    self._active = True
                    logger.info("✓ System sleep inhibition active (caffeinate: preventing idle sleep/suspend)")
                    return True
                except Exception as e:
                    logger.debug(f"Failed to launch caffeinate: {e}")

        # 3. Windows Support (SetThreadExecutionState)
        elif platform.startswith("win"):
            try:
                import ctypes
                ES_CONTINUOUS = 0x80000000
                ES_SYSTEM_REQUIRED = 0x00000001
                ES_DISPLAY_REQUIRED = 0x00000002
                ctypes.windll.kernel32.SetThreadExecutionState(
                    ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
                )
                self._active = True
                logger.info("✓ System sleep inhibition active (Windows: SetThreadExecutionState)")
                return True
            except Exception as e:
                logger.debug(f"Failed to set Windows thread execution state: {e}")

        logger.debug("Sleep inhibitor could not find a supported OS power management tool. Proceeding normally.")
        return False

    def stop(self) -> None:
        """Releases the sleep inhibition lock."""
        if not self._active and not self.proc:
            return

        if self.proc:
            try:
                import signal
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
                self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None

        if sys.platform.startswith("win") and self._active:
            try:
                import ctypes
                ES_CONTINUOUS = 0x80000000
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
            except Exception:
                pass

        if self._active:
            self._active = False
            logger.info("System sleep inhibition released.")

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()
