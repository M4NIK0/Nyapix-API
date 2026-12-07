import sys

if __name__ == "__main__":
    try:
        from src.gui.app import main
    except ImportError as e:
        print(f"The GUI needs PySide6 ({e}). Install it with: pdm install -G gui")
        sys.exit(1)
    sys.exit(main())
