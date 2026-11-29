import sys, time, rclpy
from rcl_interfaces.srv import ListParameters, GetParameters
rclpy.init(); node = rclpy.create_node("_param_diag")
def call(t, srv, req, to=30):
    c = node.create_client(t, srv)
    if not c.wait_for_service(timeout_sec=to): node.destroy_client(c); return "NO SERVICE"
    f = c.call_async(req); t0 = time.monotonic()
    rclpy.spin_until_future_complete(node, f, timeout_sec=to)
    dt = time.monotonic() - t0; node.destroy_client(c)
    return (f.result() if f.done() else None), dt
time.sleep(3)
for n in sys.argv[1:]:
    r = ListParameters.Request(); r.depth = 0
    res = call(ListParameters, f"{n}/list_parameters", r)
    if not isinstance(res, tuple) or res[0] is None: print(n, "LIST FAILED", res); continue
    names = list(res[0].result.names); print(f"{n}: list {len(names)} names ({len(set(names))} unique) in {res[1]:.2f}s")
    g = GetParameters.Request(); g.names = sorted(set(names))
    got, dt = call(GetParameters, f"{n}/get_parameters", g)
    print(f"  get all: {'TIMEOUT' if got is None else len(got.values)} values in {dt:.2f}s")
    if got is None or len(got.values) != len(g.names):
        bad = []
        for nm in g.names:
            g1 = GetParameters.Request(); g1.names = [nm]
            r1, _ = call(GetParameters, f"{n}/get_parameters", g1, 5)
            if r1 is None or len(r1.values) != 1: bad.append(nm)
            elif r1.values[0].type == 0: bad.append(nm + " (NOT_SET)")
        print(f"  individually failing: {len(bad)}: {bad[:20]}")
    types = {}
    if got is not None:
        for v in got.values: types[v.type] = types.get(v.type, 0) + 1
    print("  types:", types)
