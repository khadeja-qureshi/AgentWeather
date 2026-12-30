"""Four-node scaffold. Callbacks are injected by your hourly job, not mocks in production."""
from time import perf_counter
from typing import TypedDict
from langgraph.graph import StateGraph, START, END


class State(TypedDict, total=False):
    run_id: str
    city: str
    previous: dict
    forecast: list
    alerts: list
    report: str
    retrain: bool
    drift: list
    decisions: list


def build(forecast, alert, report, drift, log):
    """Each callback returns a partial state plus a 'reason' string.
    log writes an append-only decision and returns None. Log LLM attempts separately.
    """
    graph = StateGraph(State)

    def wrap(name, callback):
        def node(state):
            start = perf_counter()
            record = dict(run_id=state["run_id"], agent=name, city=state["city"])
            try:
                change = dict(callback(state))
                record.update(reason=change.pop("reason"),status=change.pop("status","ok"))
            except Exception as exc:
                record.update(status="failed",reason=type(exc).__name__)
                raise
            finally:
                record.update(latency_ms=round((perf_counter()-start)*1000))
                log(record)
            return {**change, "decisions":[*state.get("decisions",[]),record]}
        return node

    last = START
    for name, fn in [("forecast_agent",forecast),("alert_agent",alert),
                     ("report_agent",report),("drift_agent",drift)]:
        graph.add_node(name,wrap(name,fn))
        graph.add_edge(last,name)
        last = name
    graph.add_edge(last,END)
    return graph.compile()
