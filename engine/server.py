"""Hair swap engine process.

Protocol (JSON lines): stdin  {"id": 1, "cmd": "swap", "a": "/path/1.jpg", "b": "/path/2.jpg"}
                       stdout {"type": "ready"} | {"id", "type": "progress", "msg"}
                              | {"id", "type": "done", "out1", "out2", "notes"} | {"id", "type": "error", "msg"}
CLI test: server.py --once A.jpg B.jpg OUT_DIR [overlay|shell]
"""
import os
import sys
import json
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("MPLCONFIGDIR", os.path.join(os.environ.get("TMPDIR", "/tmp"), "hairswap-mpl"))
os.environ.setdefault("GLOG_minloglevel", "2")
_proto = sys.stdout
sys.stdout = sys.stderr  # library prints must not corrupt the protocol


def send(obj):
    _proto.write(json.dumps(obj) + "\n")
    _proto.flush()


from core import Models, EngineError, ROOT  # noqa: E402
from pipeline import swap_pair  # noqa: E402

RESULTS = os.environ.get("HAIRSWAP_RESULTS") or os.path.join(ROOT, "results")


def main():
    models = Models()
    if len(sys.argv) >= 5 and sys.argv[1] == "--once":
        t = time.time()
        res = swap_pair(sys.argv[2], sys.argv[3], sys.argv[4], models,
                        progress=lambda m: print("..", m, file=sys.stderr),
                        force_mode=sys.argv[5] if len(sys.argv) > 5 else None)
        res["seconds"] = round(time.time() - t, 1)
        send(res)
        return
    models.warmup()
    send({"type": "ready"})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        rid = None
        try:
            req = json.loads(line)
            rid = req.get("id")
            if req.get("cmd") != "swap":
                raise EngineError(f"Unknown command {req.get('cmd')!r}")
            out_dir = os.path.join(RESULTS, time.strftime("%Y%m%d-%H%M%S"))
            t = time.time()
            res = swap_pair(req["a"], req["b"], out_dir, models,
                            progress=lambda m: send({"id": rid, "type": "progress", "msg": m}))
            send({"id": rid, "type": "done", "seconds": round(time.time() - t, 1), **res})
        except EngineError as e:
            send({"id": rid, "type": "error", "msg": str(e)})
        except Exception as e:  # unexpected: report + keep serving
            traceback.print_exc()
            send({"id": rid, "type": "error", "msg": f"Unexpected error: {e}"})


if __name__ == "__main__":
    main()
