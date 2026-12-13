"""Print Mermaid directly from the compiled graph; no DB read or model invocation."""
from app.investment.graph import build_graph

if __name__ == '__main__':
    print(build_graph('diagram-only', 'diagram-only', {'document_ids': []}).get_graph().draw_mermaid())
