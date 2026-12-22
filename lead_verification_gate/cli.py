"""Console entry point: lead-gate [check flags | demo | serve]."""
import argparse
import sys

from .lead_check import main as check_main


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "demo":
        from .demo import run_demo
        return run_demo(as_json="--json" in argv[1:])
    if argv and argv[0] == "serve":
        ap = argparse.ArgumentParser(prog="lead-gate serve")
        ap.add_argument("--host", default="127.0.0.1")
        ap.add_argument("--port", type=int, default=8790)
        ap.add_argument("--history", help="JSON or JSONL history for template matching")
        ap.add_argument("--offline", action="store_true",
                        help="no network; verdicts cap at plausible-unverified-live")
        args = ap.parse_args(argv[1:])
        from .server import serve
        return serve(args.host, args.port, args.history, args.offline)
    if argv and argv[0] == "check":
        argv = argv[1:]
    return check_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
