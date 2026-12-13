"""Ask FinDoc main orchestrator: LangGraph flow with LangChain tool calling.

- models.py   LangChain selected-provider model (same GPT-5.4-mini and provider configuration)
- router.py   LangChain tools (route tools + data tools) and the plan they produce
- graph.py    LangGraph graphs: the front door (plan -> route) and research
              (run tools in parallel -> compose a cited, streamed answer)
"""
