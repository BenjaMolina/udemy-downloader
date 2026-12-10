"""PyInstaller entrypoint for the DRM sidecar.

Wraps the normal CLI (`python -m udemy_downloader`) into a standalone
executable so the Electron app can spawn it without a Python runtime.
"""

from udemy_downloader.main import main

if __name__ == "__main__":
    main()
