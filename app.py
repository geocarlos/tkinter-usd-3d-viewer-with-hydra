import argparse
import sys


def parse_args():
    parser = argparse.ArgumentParser(description="Tkinter USD 3D Viewer")
    parser.add_argument("file", nargs="?", help="USD file to open (.usd, .usda, .usdc, .usdz)")
    if sys.platform == "win32":
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--register", action="store_true",
                           help="open USD files with this viewer from Windows Explorer (current user)")
        group.add_argument("--unregister", action="store_true",
                           help="undo --register")
    return parser.parse_args()


def main():
    args = parse_args()

    if getattr(args, "register", False):
        import file_association
        try:
            kept = file_association.register()
        except RuntimeError as exc:
            sys.exit(str(exc))
        print("Registered. Right-click a USD file to open it with this viewer.")
        if kept:
            print(f"Double-click still uses your current default app for: {', '.join(kept)}")
        return
    if getattr(args, "unregister", False):
        import file_association
        file_association.unregister()
        print("Unregistered.")
        return

    from main_window import USDViewerTk
    app = USDViewerTk()
    if args.file:
        app.update()  # show the window (and create its GL context) before a possibly slow load
        app.open_path(args.file)
    app.mainloop()


if __name__ == "__main__":
    main()
