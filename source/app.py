# workflow_graph.py
from langgraph.graph import StateGraph, START, END
from utils.workflow_graph_state import WorkflowGraphState
from nodes.load_config_node import load_config_node
from nodes.browser_connection_node import check_browser_connection_node
from nodes.connect_browser_node import connect_browser_node
from nodes.create_workflow_tabs_node import create_workflow_tabs_node
# Import execute_workflows_node for resume
from nodes.execute_workflows_node import execute_workflows_node



# ============================================
# Conditional Edges
# ============================================
def after_load_config(state: WorkflowGraphState) -> str:
    """Config loaded? → check browser. Failed? → stop."""
    if state.get("error_message"):
        return "end"
    return "check_browser"


def after_check_browser(state: WorkflowGraphState) -> str:
    """Browser accessible? → connect. Not accessible? → stop."""
    if not state.get("browser_accessible"):
        return "end"
    return "connect_browser"


def after_connect_browser(state: WorkflowGraphState) -> str:
    """Browser connected? → create tabs. Failed? → stop."""
    if state.get("current_step") != "browser_connected":
        return "end"
    return "create_tabs"


def after_create_tabs(state: WorkflowGraphState) -> str:
    """Tabs created? → execute workflows. Failed? → stop."""
    if state.get("current_step") != "tabs_created":
        return "end"
    return "execute_workflows"


def after_execute_workflows(state: WorkflowGraphState) -> str:
    """Workflows complete? → end. Paused? → end."""
    return "end"


# ============================================
# Build Graph
# ============================================
def build_graph():
    graph = StateGraph(WorkflowGraphState)
    
    # --- Nodes ---
    graph.add_node("load_config", load_config_node)
    graph.add_node("check_browser", check_browser_connection_node)
    graph.add_node("connect_browser", connect_browser_node)
    graph.add_node("create_tabs", create_workflow_tabs_node)
    
    
    
    
    graph.add_node("execute_workflows", execute_workflows_node)
    
    # --- Edges ---
    graph.add_edge(START, "load_config")
    
    graph.add_conditional_edges(
        "load_config",
        after_load_config,
        {
            "check_browser": "check_browser",
            "end": END
        }
    )
    
    graph.add_conditional_edges(
        "check_browser",
        after_check_browser,
        {
            "connect_browser": "connect_browser",
            "end": END
        }
    )
    
    graph.add_conditional_edges(
        "connect_browser",
        after_connect_browser,
        {
            "create_tabs": "create_tabs",
            "end": END
        }
    )
    
    graph.add_conditional_edges(
        "create_tabs",
        after_create_tabs,
        {
            "execute_workflows": "execute_workflows",
            "end": END
        }
    )
    
    graph.add_conditional_edges(
        "execute_workflows",
        after_execute_workflows,
        {
            "end": END
        }
    )
    
    # --- Compile ---
    return graph.compile()






# run_graph.py
import asyncio
from browser_use import Tools



async def run_workflow(config_file_path: str = "config.json"):
    """Run the complete workflow graph from the beginning"""
    
    print("="*60)
    print("WORKFLOW EXECUTION ENGINE")
    print("="*60)
    
    # Build graph
    print("\n[1] Building graph...")
    graph = build_graph()
    print("✓ Graph built")
    
    # Initial state
    initial_state: WorkflowGraphState = {
        "config_file_path": config_file_path,
        "full_config": None,
        "browser_connection_url": None,
        "browser_accessible": False,
        "browser_instance": None,
        "tools": Tools(),
        "workflows": None,
        "global_settings": None,
        "current_workflow_index": 0,
        "current_step_index": 0,
        "workflow_results": {},
        "execution_paused": False,
        "pause_reason": None,
        "resume_from_step": None,
        "requires_human_intervention": False,
        "intervention_data": None,
        "error_message": None,
        "current_step": "start"
    }
    
    # Run graph
    print(f"\n[2] Running graph with config: {config_file_path}\n")
    result = await graph.ainvoke(initial_state)
    
    # Print results
    return result


async def resume_workflow(paused_state: WorkflowGraphState, resume_from_step: int = None):
    """
    Resume a paused workflow
    
    Args:
        paused_state: The state that was paused
        resume_from_step: Optional step index to resume from (overrides current position)
    """
    
    print("="*60)
    print("RESUMING WORKFLOW")
    print("="*60)
    
    # Validate state
    if not paused_state.get("execution_paused"):
        print("⚠️  State is not paused. Use run_workflow() instead.")
        return paused_state
    
    # Set resume point if specified
    if resume_from_step is not None:
        paused_state["resume_from_step"] = resume_from_step
        print(f"▶️  Will resume from step index: {resume_from_step}")
    
    # Build graph and resume
    graph = build_graph()
    
    # Call execute_workflows_node directly since we're already setup
    result = await execute_workflows_node(paused_state)
    
    # Print results
    print_results(result)
    
    return result


def print_results(result: WorkflowGraphState):
    """Print execution results"""
    
    print("\n" + "="*60)
    print("EXECUTION RESULTS")
    print("="*60)
    
    print(f"\nFinal State: {result.get('current_step')}")
    print(f"Error: {result.get('error_message', 'None')}")
    
    if result.get("execution_paused"):
        print(f"\n⏸️  PAUSED")
        print(f"Reason: {result.get('pause_reason')}")
        if result.get("intervention_data"):
            intervention = result["intervention_data"]
            print(f"Workflow: {intervention.get('workflow_name')}")
            print(f"Step: {intervention.get('step_name')} (index {intervention.get('step_index')})")
            print(f"\n💡 To resume, call: await resume_workflow(result)")
            print(f"💡 To resume from different step: await resume_workflow(result, resume_from_step=5)")
    
    # Print workflow results
    workflow_results = result.get("workflow_results", {})
    if workflow_results:
        print(f"\n{'='*60}")
        print("WORKFLOW RESULTS")
        print("="*60)
        
        for workflow_name, workflow_result in workflow_results.items():
            status = workflow_result.get("status")
            status_icon = {
                "completed": "✅",
                "failed": "❌",
                "paused": "⏸️",
                "skipped": "⏭️",
                "running": "🔄"
            }.get(status, "❓")
            
            print(f"\n{status_icon} {workflow_name}")
            print(f"   Status: {status}")
            print(f"   Steps Completed: {workflow_result.get('steps_completed')}")
            print(f"   Steps Failed: {workflow_result.get('steps_failed')}")




# Run
if __name__ == "__main__":
    result = asyncio.run(run_workflow("config.json"))
    
    # If paused, can resume like this:
    # result = asyncio.run(resume_workflow(result))