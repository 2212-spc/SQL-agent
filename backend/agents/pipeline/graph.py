"""
LangGraph graph builder - constructs the agent execution graph.
"""
import logging

from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode

from backend.agents.pipeline.state import AgentState
from backend.agents.pipeline.config import PipelineConfig
from backend.agents.pipeline.nodes.routing import routing_node, should_route
from backend.agents.pipeline.nodes.understanding import query_understanding_node
from backend.agents.pipeline.nodes.retrieval import retrieve_knowledge_node
from backend.agents.pipeline.nodes.generation import agent_node, should_continue
from backend.agents.pipeline.nodes.tool_processing import process_tool_output_node
from backend.agents.pipeline.nodes.validation import validate_sql_aliases_node, should_validate_sql
from backend.agents.pipeline.nodes.export import export_data_node
from backend.agents.pipeline.nodes.finish import finish_node

logger = logging.getLogger(__name__)


def build_graph(config: PipelineConfig) -> StateGraph:
    """
    Build the LangGraph execution graph.

    Graph structure (with Router integration):

    START → routing → [conditional]
        ├─ fast → agent (skip RAG)
        ├─ standard → query_understanding → retrieve_knowledge → agent
        └─ full → query_understanding → retrieve_knowledge → agent

    agent → [conditional]
        ├─ continue → tools → process_tool_output → validate_sql_aliases → [conditional]
        │                                                                     ├─ retry → agent
        │                                                                     └─ continue → agent
        ├─ export_data → data_export → END
        ├─ finish → END
        └─ error → finish → END
    """
    graph = StateGraph(AgentState)

    # Create node wrappers that bind config
    def _routing(state):
        return routing_node(state, config)

    def _understanding(state):
        return query_understanding_node(state, config)

    def _retrieval(state):
        return retrieve_knowledge_node(state, config)

    def _agent(state):
        return agent_node(state, config)

    def _process_tool_output(state):
        return process_tool_output_node(state, config)

    def _validate(state):
        return validate_sql_aliases_node(state, config)

    def _finish(state):
        return finish_node(state, config)

    def _export(state):
        return export_data_node(state, config)

    def _should_continue(state):
        return should_continue(state, config)

    def _should_validate(state):
        return should_validate_sql(state, config)

    def _should_route(state):
        return should_route(state, config)

    # Add all nodes
    graph.add_node("routing", _routing)

    if config.use_query_improvements:
        graph.add_node("query_understanding", _understanding)

    graph.add_node("retrieve_knowledge", _retrieval)
    graph.add_node("agent", _agent)
    graph.add_node("tools", ToolNode(config.tools))
    graph.add_node("process_tool_output", _process_tool_output)
    graph.add_node("validate_sql_aliases", _validate)
    graph.add_node("finish", _finish)
    graph.add_node("data_export", _export)

    # Entry point: routing
    graph.set_entry_point("routing")

    # Routing conditional edges
    if config.use_query_improvements:
        graph.add_conditional_edges(
            "routing",
            _should_route,
            {
                "fast": "agent",  # Skip RAG for simple queries
                "standard": "query_understanding",
                "full": "query_understanding",
            },
        )
        graph.add_edge("query_understanding", "retrieve_knowledge")
    else:
        graph.add_conditional_edges(
            "routing",
            _should_route,
            {
                "fast": "agent",
                "standard": "retrieve_knowledge",
                "full": "retrieve_knowledge",
            },
        )

    graph.add_edge("retrieve_knowledge", "agent")

    # Agent conditional edges
    graph.add_conditional_edges(
        "agent",
        _should_continue,
        {
            "continue": "tools",
            "finish": "finish",
            "export_data": "data_export",
            "error": "finish",
        },
    )

    # Tool execution pipeline
    graph.add_edge("tools", "process_tool_output")
    graph.add_edge("process_tool_output", "validate_sql_aliases")

    # Validation conditional edges
    graph.add_conditional_edges(
        "validate_sql_aliases",
        _should_validate,
        {
            "retry": "agent",
            "continue": "agent",
        },
    )

    # Terminal edges
    graph.add_edge("finish", END)
    graph.add_edge("data_export", END)

    return graph
