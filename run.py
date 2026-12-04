import sys

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--apply-update":
        from instant_transmission.apply_update import run
        run(sys.argv[2:])
    else:
        from instant_transmission.ui import main
        raise SystemExit(main())
