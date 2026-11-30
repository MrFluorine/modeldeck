"""Entry point for packaged builds (PyInstaller): `python -m modeldeck` does not apply inside an .exe."""
from modeldeck.app import main

if __name__ == "__main__":
    main()
