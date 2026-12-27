"""PyInstaller giriş noktası."""
import os
import multiprocessing
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
if __name__ == "__main__":
    multiprocessing.freeze_support()
    from jarvis.__main__ import main
    raise SystemExit(main())
