"""Optional pytest plugin. Count response statuses by route template only."""
import json
from collections import defaultdict

from main import app

observed = defaultdict(set)


@app.middleware("http")
async def observe_routes(request, call_next):
    response = await call_next(request)
    route = request.scope.get("route")
    if route and request.method != "OPTIONS":
        observed[request.method + " " + route.path].add(response.status_code)
    return response


def pytest_terminal_summary(terminalreporter):
    paths = app.openapi()["paths"]
    data = {verb.upper() + " " + path: sorted(observed[verb.upper() + " " + path])
            for path, methods in paths.items() for verb in methods}
    terminalreporter.write_line("QA_ROUTES=" + json.dumps(data, sort_keys=True))
