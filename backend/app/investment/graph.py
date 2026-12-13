"""Executable hierarchical investment StateGraph, with bounded targeted correction."""
import time
from langgraph.graph import StateGraph, START, END
from langchain_core.runnables import RunnableConfig
from app.db.session import SessionLocal
from .state import BoardState
from .nodes import create_nodes
from .tools import BoardTools, event
from .checkpointer import OwnedCheckpointSaver
from .policy import policy
from .observability import observation, CURRENT_NODE
STAGES = {'intake': 'guardrails', 'manager_plan': 'thinking', 'dispatch': 'focused', 'fundamental': 'calculating', 'market': 'searching', 'risk': 'focused', 'portfolio': 'calculating', 'verify': 'verifying', 'manager_synthesis': 'focused', 'critic': 'verifying', 'finalize': 'verifying', 'human_review': 'focused'}

def build_graph(owner, run_id, request, read_all=False, execution_lease=None):
    tools = BoardTools(owner, run_id, request, read_all, execution_lease)

    def wrap(name, fn):

        def run(state, config: RunnableConfig):
            if time.time() > config['configurable'].get('board_deadline', state.get('started', time.time()) + policy().run_timeout):
                raise TimeoutError('Board execution deadline exceeded; resume starts a new bounded window.')
            token = CURRENT_NODE.set(name)
            start = time.perf_counter()
            try:
                with observation('board.node.' + name, node=name, correction_round=state.get('corrections', 0)):
                    event(owner, run_id, name, 'refining' if state.get('status') == 'correcting' else STAGES[name], transition='started')
                    result = fn(state)
                    event(owner, run_id, name, STAGES[name], transition='completed', status=result.get('status'),
                          issues=result.get('issues', []), selected_task=result.get('current'), elapsed_ms=round((time.perf_counter()-start)*1000, 2))
                    return result
            except Exception as exc:
                event(owner, run_id, name, STAGES[name], transition='failed', error_type=type(exc).__name__,
                      http_status=getattr(exc, 'status_code', None), elapsed_ms=round((time.perf_counter()-start)*1000, 2))
                raise
            finally:
                CURRENT_NODE.reset(token)
        return run
    g = StateGraph(BoardState)
    nodes = create_nodes(owner, run_id, request, read_all, tools, SessionLocal)
    for name, fn in nodes.items():
        g.add_node(name, wrap(name, fn))
    g.add_edge(START, 'intake')
    g.add_edge('intake', 'manager_plan')
    g.add_edge('manager_plan', 'dispatch')
    g.add_conditional_edges('dispatch', lambda s: s['current'], {n: n for n in ('fundamental', 'market', 'risk', 'portfolio', 'manager_synthesis', 'human_review')})
    for n in ('fundamental', 'market', 'risk', 'portfolio'):
        g.add_edge(n, 'verify')
    g.add_conditional_edges('verify', lambda s: 'human_review' if s['status'] == 'needs_review' else 'dispatch', {'dispatch': 'dispatch', 'human_review': 'human_review'})
    g.add_edge('manager_synthesis', 'critic')
    g.add_conditional_edges('critic', lambda s: 'dispatch' if s['status'] == 'correcting' else 'human_review' if s['status'] == 'needs_review' else 'finalize', {'dispatch': 'dispatch', 'human_review': 'human_review', 'finalize': 'finalize'})
    g.add_edge('finalize', END)
    g.add_edge('human_review', END)
    return g.compile(checkpointer=OwnedCheckpointSaver(owner, run_id, execution_lease), interrupt_after='*')
