"""Launch the local Jarvis desktop assistant."""

import sys


def main() -> None:
    if "--classic" not in sys.argv:
        try:
            import webview  # noqa: F401
        except ImportError:
            pass  # The classic window needs nothing extra.
        else:
            from jarvis_web import main as launch_web

            launch_web()
            return
    from jarvis_gui import main as launch_gui

    launch_gui()


if __name__ == "__main__":
    main()
