"""Pioneer onboard entry point. The default command serves photos, without flying."""
import argparse
from pathlib import Path

from board import SPOOL, run_onboard
from route import load_plan, print_plan
from transfer import serve

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="serve",
                        choices=("serve", "camera", "plan", "fly"))
    parser.add_argument("--room", type=Path, default=ROOT / "room.test.json",
                        help="Route configuration for plan and fly")
    parser.add_argument("--host", default="10.42.0.1", help="Photo server bind address")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--confirm-down", action="store_true",
                        help="Confirm the ground JPEG shows the camera pointing down")
    args = parser.parse_args()
    if args.command == "fly" and not args.confirm_down:
        parser.error("Run camera and check its JPEG points down; then use fly --confirm-down")
    try:
        if args.command == "serve":
            serve(SPOOL, args.host, args.port)
        elif args.command == "camera":
            run_onboard()
        else:
            plan = load_plan(args.room)
            print_plan(plan)
            if args.command == "fly":
                run_onboard(plan)
    except KeyboardInterrupt:
        print("Interrupted", flush=True)
        return 130
    except Exception as exc:
        print(f"Stopped: {type(exc).__name__}: {exc}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
