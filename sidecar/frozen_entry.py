"""PyInstaller entry point for the frozen sidecar.

PyInstaller freezes a *script*, not a `-m package` invocation, so this thin shim exists to call
`kitten_sidecar.__main__.main()` the same way `python -m kitten_sidecar` does. Keeping it as a
real committed file (rather than generating it inside build.py) makes the frozen build
reproducible and greppable. See build.py for how it's wired.
"""
from kitten_sidecar.__main__ import main

if __name__ == "__main__":
    main()
